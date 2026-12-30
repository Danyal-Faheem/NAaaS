"""Reads ahead for the worker on a computer with time to spare: answers what `python -m naaas.ahead inputs` wrote. It needs neither
the texts nor the database, and it can be stopped at any time: started again, it goes on where it was.

    python tools/read_ahead.py MODEL.onnx MODEL.jsonl.gz answers.jsonl                on the processors, with the worker's own onnxruntime
    python tools/read_ahead.py MODEL.onnx MODEL.jsonl.gz answers.jsonl --chip cuda    on a graphics chip, with torch (also for ROCm)"""
import argparse
import gzip
import hashlib
import itertools
import json
import os
import time
from concurrent.futures import ThreadPoolExecutor

import numpy as np


def on_processors(path, side):
    """A function that answers inputs one at a time on one thread each, as the worker does, `side` of them side by side."""
    import onnxruntime as ort
    ort.disable_telemetry_events()
    so = ort.SessionOptions()
    so.intra_op_num_threads = so.inter_op_num_threads = 1
    model = ort.InferenceSession(path, so, providers=["CPUExecutionProvider"])
    names, pool = {i.name for i in model.get_inputs()}, ThreadPoolExecutor(side)

    def one(ids, types):
        ids = np.array([ids], np.int64)
        feed = {"input_ids": ids, "attention_mask": np.ones_like(ids), "token_type_ids": np.array([types], np.int64)}
        return model.run(None, {name: feed[name] for name in names})[0].reshape(-1).tolist()
    return lambda inputs: list(pool.map(one, *zip(*inputs)))


def on_chip(path, device, most):
    """A function that answers inputs in batches of like length, of at most this many token numbers with the padding."""
    import torch
    from chip import Model
    model = Model(path, device)

    def answers(inputs):
        found, waiting = [None] * len(inputs), sorted(range(len(inputs)), key=lambda k: len(inputs[k][0]))
        while waiting:
            longest = len(inputs[waiting[-1]][0])
            batch = waiting[-max(1, most // longest):]
            del waiting[-len(batch):]
            feed = {name: torch.zeros(len(batch), longest, dtype=torch.int64) for name in ("input_ids", "attention_mask", "token_type_ids")}
            for row, k in enumerate(batch):
                for name, numbers in zip(feed, (inputs[k][0], [1] * len(inputs[k][0]), inputs[k][1])):
                    feed[name][row, :len(numbers)] = torch.tensor(numbers)
            for k, z in zip(batch, model(**{name: feed[name] for name in model.inputs})):
                found[k] = z.reshape(-1).tolist()
        return found
    return answers


def answered(answers, lines):
    """These lines of the inputs, with the model's raw answer in place of what it read."""
    rows = [json.loads(line) for line in lines]
    inputs = [(ids, types) for row in rows for ids, types in zip(row["ids"], row.get("types") or [[0] * len(ids) for ids in row["ids"]])]
    made = iter(answers(inputs))
    for row in rows:
        row.pop("types", None)
        logits = [z for _ in row.pop("ids") for z in next(made)]
        yield json.dumps({**row, "logits": logits}) + "\n"


def already(target, head):
    """The fingerprints that are answered. A last line that was being written when the reader stopped is cut off."""
    if not os.path.exists(target):
        return set()
    with open(target, "rb+") as f:
        if (first := f.readline()) and first != head.encode():
            raise SystemExit("this file holds the answers of another model")
        f.seek(0)
        whole = [line for line in f if line.endswith(b"\n")]
        f.truncate(sum(map(len, whole)))
    return {json.loads(line).get("read") for line in whole}


def main(args=None):
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("model")
    p.add_argument("inputs")
    p.add_argument("answers")
    p.add_argument("--side", type=int, default=os.cpu_count(), help="how many inputs side by side on the processors")
    p.add_argument("--chip", help="cuda, or mps on a Mac")
    p.add_argument("--most", type=int, default=32768, help="token numbers in one batch on the chip; 32768 need about 6 GB")
    p.add_argument("--rest", type=float, default=0.0, help="the share of the time that the reader leaves the computer alone")
    a = p.parse_args(args)
    with gzip.open(a.inputs, "rt", encoding="utf-8") as lines, open(a.model, "rb") as f:
        head = next(lines)
        if json.loads(head)["model"] != hashlib.file_digest(f, "sha256").hexdigest():
            raise SystemExit("these inputs are for another model file")
        done = already(a.answers, head)
        waiting = (line for line in lines if json.loads(line)["read"] not in done)
        answers = on_chip(a.model, a.chip, a.most) if a.chip else on_processors(a.model, a.side)
        with open(a.answers, "a", encoding="utf-8") as out:
            if not done:
                out.write(head)
            n, started = 0, time.time()
            while step := list(itertools.islice(waiting, 4096 if a.chip else 512)):
                began = time.time()
                out.writelines(answered(answers, step))
                out.flush()
                n += len(step)
                time.sleep((time.time() - began) * a.rest / (1 - a.rest))
                print(time.strftime("%F %T"), f"{n} answered, {n / (time.time() - started):.1f} a second", flush=True)
    print("all answered")


if __name__ == "__main__":
    main()
