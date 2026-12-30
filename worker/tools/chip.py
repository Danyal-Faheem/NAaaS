"""Runs the worker's ONNX files on a graphics chip, many inputs at a time, step by step as the file says. onnxruntime can't do that
with the compressed files, and their answers differ from those of the model they were made of.

What goes into a compressed step is rounded to 256 values between the smallest and the largest one of the whole input, so here
that is worked out for each input of a batch, without its padding. The numbers in between still differ in their last digits from
those of another processor. In a file whose layers are compressed that is enough to turn an answer the model wasn't sure of: see
--slack in naaas/ahead.py."""
import math
import mmap
import struct

import numpy as np
import torch

NUMPY = {1: np.float32, 2: np.uint8, 3: np.int8, 6: np.int32, 7: np.int64, 9: np.bool_}
TORCH = {1: torch.float32, 7: torch.int64, 9: torch.bool}


# The file is a protobuf message. Read here in place, without a copy: the word table alone has 200 MB.
def number(b, at):
    value = shift = 0
    while True:
        byte = b[at]
        at += 1
        value |= (byte & 127) << shift
        shift += 7
        if byte < 128:
            return value, at


def fields(b, at, end):
    """Each field of a message: its number, and its value or where its bytes are."""
    while at < end:
        key, at = number(b, at)
        if key & 7 == 0:
            value, at = number(b, at)
        else:
            size, at = number(b, at) if key & 7 == 2 else ({1: 8, 5: 4}[key & 7], at)
            value, at = (at, at + size), at + size
        yield key >> 3, value


def whole(b, value):
    """The whole numbers of a field that holds one or many."""
    found, (at, end) = [value], (0, 0) if isinstance(value, int) else value
    if end:
        found = []
        while at < end:
            one, at = number(b, at)
            found.append(one)
    return [v - (v >> 63 << 64) for v in found]


def array(b, where):
    dims, name, raw, kind, listed = [], "", None, None, []
    for field, value in fields(b, *where):
        if field == 1:
            dims += whole(b, value)
        elif field == 2:
            kind = NUMPY[value]
        elif field == 4:
            listed += np.frombuffer(b, np.float32, (value[1] - value[0]) // 4, value[0]).tolist()
        elif field in (5, 7):
            listed += whole(b, value)
        elif field == 8:
            name = bytes(b[slice(*value)]).decode()
        elif field == 9:
            raw = value
        elif field in (10, 11, 13) or field == 14 and value:
            raise ValueError("numbers stored in a way that isn't read here")
    return name, (np.frombuffer(b, kind, (raw[1] - raw[0]) // np.dtype(kind).itemsize, raw[0]) if raw else np.array(listed, kind)).reshape(dims)


def graph(path):
    """(steps, tables by name, names of the inputs, name of the output). A step: (operation, inputs, outputs, settings)"""
    with open(path, "rb") as f:
        b = mmap.mmap(f.fileno(), 0, access=mmap.ACCESS_READ)
    text = lambda value: bytes(b[slice(*value)]).decode()
    steps, tables, given, made = [], {}, [], []
    for field, value in fields(b, *dict(fields(b, 0, len(b)))[7]):
        if field == 1:
            step = {1: [], 2: [], 4: [""], 5: []}
            for part, where in fields(b, *value):
                if part in step:
                    step[part].append(where if part == 5 else text(where))
            settings = {}
            for where in step[5]:
                name, setting = "", None
                for part, got in fields(b, *where):
                    if part == 1:
                        name = text(got)
                    elif part == 2:
                        setting, = struct.unpack("<f", b[slice(*got)])
                    elif part == 3:
                        setting, = whole(b, got)
                    elif part == 5:
                        setting = array(b, got)[1]
                    elif part == 8:
                        setting = (setting or []) + whole(b, got)
                settings[name] = setting
            steps.append((step[4][-1], step[1], step[2], settings))
        elif field == 5:
            name, table = array(b, value)
            tables[name] = table
        elif field in (11, 12):
            (given if field == 11 else made).append(text(dict(fields(b, *value))[1]))
    return steps, tables, given, made[0]


class Model:
    """The file's steps as methods of the same name. Shapes and single numbers stay on the processor, the rest is on the chip."""

    def __init__(self, path, device):
        steps, tables, self.inputs, self.output = graph(path)
        self.device = torch.device(device)
        # The word table stays where it is; only the rows in use go to the chip.
        self.words = {name: tables.pop(name) for name in {ins[0] for op, ins, *_ in steps if op == "Gather"} & tables.keys() if tables[name].dtype == np.uint8}
        self.fixed = {name: self.put(table) for name, table in tables.items()} | {outs[0]: self.put(at["value"]) for op, _, outs, at in steps if op == "Constant"}
        self.steps, last = [], {}
        for op, ins, outs, at in steps:
            if op != "Constant":
                last |= dict.fromkeys(ins + outs, len(self.steps))
                self.steps.append((getattr(self, op), ins, outs, at, []))
        for name, k in last.items():
            if name not in self.fixed and name not in self.words and name != self.output:
                self.steps[k][-1].append(name)  # not needed after this step

    def put(self, table):
        table = torch.from_numpy(table.copy())
        return table.to(self.device) if table.dim() and table.dtype not in (torch.int64, torch.bool) else table

    @torch.inference_mode()
    def __call__(self, **given):
        """given: whole numbers [inputs, longest]. attention_mask says which of them are padding."""
        given["attention_mask"] = given["attention_mask"].to(self.device)  # what is made of it is as large as the attention
        self.real = given["attention_mask"].bool()
        now = {**self.fixed, **self.words, **given}
        for step, ins, outs, at, over in self.steps:
            made = step(*(now[name] for name in ins), **at)
            now.update(zip(outs, made if isinstance(made, tuple) else (made,)))
            for name in over:
                now.pop(name, None)
        return now[self.output].float().cpu().numpy()

    def together(self, a, b):
        return (a.to(self.device), b.to(self.device)) if a.device != b.device and a.dim() and b.dim() else (a, b)

    Shape = staticmethod(lambda x: torch.tensor(x.shape))
    Cast = staticmethod(lambda x, to: x.to(TORCH[to]))
    ConstantOfShape = staticmethod(lambda shape, value: torch.full(shape.tolist(), value.item()))
    Range = staticmethod(lambda start, end, step: torch.arange(start.item(), end.item(), step.item()))
    Flatten = staticmethod(lambda x, axis: x.reshape(math.prod(x.shape[:axis]), -1))
    Squeeze = staticmethod(lambda x, axes: x.squeeze(tuple(axes.tolist())))
    Concat = staticmethod(lambda *parts, axis: torch.cat(parts, axis))
    Reshape = staticmethod(lambda x, shape, allowzero=0: x.reshape([x.shape[i] if n == 0 else n for i, n in enumerate(shape.tolist())]))
    Expand = staticmethod(lambda x, shape: x.expand(torch.broadcast_shapes(x.shape, shape.tolist())))
    Transpose = staticmethod(lambda x, perm: x.permute(perm))
    Split = staticmethod(lambda x, sizes, axis: torch.split(x, sizes.tolist(), axis))
    Where = staticmethod(torch.where)
    Abs, Neg, Cos, Sin, Erf, Tanh = (staticmethod(f) for f in (torch.abs, torch.neg, torch.cos, torch.sin, torch.erf, torch.tanh))
    Softmax = staticmethod(lambda x, axis: torch.softmax(x, axis))
    ReduceSum = staticmethod(lambda x, axes, keepdims: x.sum(axes.tolist(), keepdim=bool(keepdims)))
    Add, Sub, Mul, And, Equal, GreaterOrEqual, LessOrEqual, MatMul = (
        (lambda f: lambda self, a, b: f(*self.together(a, b)))(f)
        for f in (torch.add, torch.sub, torch.mul, torch.logical_and, torch.eq, torch.ge, torch.le, torch.matmul))

    def Div(self, a, b):
        return torch.div(*self.together(a, b), rounding_mode=None if a.is_floating_point() else "trunc")

    def Gather(self, x, at, axis=0):
        if isinstance(x, np.ndarray):
            return torch.from_numpy(x[at.cpu().numpy()]).to(self.device)
        if not at.dim():
            return x.select(axis, at.item())
        at = torch.where(at < 0, at + x.shape[axis], at)
        return x.index_select(axis, at.flatten().to(x.device)).reshape(*x.shape[:axis], *at.shape, *x.shape[axis + 1:])

    def Unsqueeze(self, x, axes):
        for axis in sorted(axes.tolist()):
            x = x.unsqueeze(axis)
        return x

    def Slice(self, x, starts, ends, axes, steps=None):
        if steps is not None and set(steps.tolist()) != {1}:
            raise ValueError("a slice that skips isn't done here")
        at = [slice(None)] * x.dim()
        for start, end, axis in zip(starts.tolist(), ends.tolist(), axes.tolist()):
            at[axis] = slice(start, end)
        return x[tuple(at)]

    def LayerNormalization(self, x, scale, bias, axis, epsilon):
        return torch.nn.functional.layer_norm(x, x.shape[-1:], scale, bias, epsilon)

    def DequantizeLinear(self, x, scale, zero):
        return (x.float() - zero.item()) * scale.item()

    def DynamicQuantizeLinear(self, x):
        if x.dim() == 3:
            x = x * self.real[..., None]  # 0 is always in the range
        each = tuple(range(1, x.dim()))
        low, high = x.amin(each, keepdim=True).clamp(max=0), x.amax(each, keepdim=True).clamp(min=0)
        scale = (high - low) / 255
        scale = torch.where(scale == 0, 1, scale)
        zero = torch.round(-low / scale).clamp(0, 255)
        return (torch.round(x / scale) + zero).clamp(0, 255), scale, zero

    def MatMulInteger(self, x, weights, zero, zeros):
        return (x - zero) @ (weights.float() - zeros.float())  # whole numbers below 2**24, which floats add up exactly
