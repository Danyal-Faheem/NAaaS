"""The two decision models, run on CPU one Article at a time.

Never pad or batch: the compressed models give slightly different answers when padded, and every score we rely on was
measured one input at a time on this processor type.
"""
import hashlib
import os

import numpy as np
import onnxruntime as ort
from tokenizers import Tokenizer

EVENT_LABELS = [
    "Terrorism and militancy", "Natural disaster and weather", "Accident", "Protest and unrest",
    "Courts and accountability", "Crime", "Health", "Public services", "Environment", "Education",
    "Economy and development", "Politics and governance", "Other",
]
NO_EVENT = "No event"  # the model's extra answer for an Article that reports nothing happening
REACH = ["district", "province", "country", "none"]  # how far the matter reaches; "none": abroad, or the text doesn't say
KINDS = ["report", "decision", "reaction", "opinion", "data_release", "preview", "advisory", "sport_entertainment", "other"]
ort.disable_telemetry_events()
THREADS = int(os.environ.get("MODEL_THREADS", "4"))


def sha256(path):
    with open(path, "rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest()


def softmax(z):
    e = np.exp(z - z.max())
    return e / e.sum()


class Encoder:
    """run=False leaves the model itself out: enough for what it would read, and for the fingerprint of that."""

    def __init__(self, model_path, tokenizer_path, run=True):
        if run:
            so = ort.SessionOptions()
            so.intra_op_num_threads = THREADS
            so.inter_op_num_threads = 1
            so.enable_cpu_mem_arena = False  # 130 MB less with four Articles at a time, with the same answers and no loss of speed
            self.session = ort.InferenceSession(model_path, so, providers=["CPUExecutionProvider"])
            self.inputs = {i.name for i in self.session.get_inputs()}
        self.tokenizer = Tokenizer.from_file(tokenizer_path)
        self.tokenizer.no_padding()
        self.version = [sha256(model_path), sha256(tokenizer_path)]

    def logits(self, encoding):
        ids = np.asarray(encoding.ids, dtype=np.int64)[None, :]
        feed = {"input_ids": ids, "attention_mask": np.ones_like(ids),
                "token_type_ids": np.asarray(encoding.type_ids, dtype=np.int64)[None, :]}
        out = self.session.run(None, {k: v for k, v in feed.items() if k in self.inputs})
        return out[0].reshape(-1).astype(np.float64)


class TextModel(Encoder):
    """Event type, Article kind and, from version 4 on, how far the matter reaches, from one reading of the text.

    reads: what it learned to read beside the body: "headline", and "links" for a body that still has the links to other stories."""
    EVENTS = EVENT_LABELS + [NO_EVENT]

    def __init__(self, *paths, reads=(), run=True):
        super().__init__(*paths, run=run)
        self.reads = frozenset(reads)
        self.tokenizer.enable_truncation(max_length=512)
        both = len(self.EVENTS) + len(KINDS)
        if run and (got := len(self.logits(self.tokenizer.encode("test")))) not in (both, both + len(REACH)):
            raise ValueError(f"the Event type model gives {got} answers")

    def __call__(self, text):
        return self.answers(self.logits(self.tokenizer.encode(text)))

    @classmethod
    def answers(cls, z):
        """(probability of each of EVENTS, of each of KINDS, of each of REACH or None if it wasn't trained for that)"""
        kinds, reach = len(cls.EVENTS), len(cls.EVENTS) + len(KINDS)
        return softmax(z[:kinds]), softmax(z[kinds:reach]), softmax(z[reach:]) if len(z) > reach else None


class MainPlaceModel(Encoder):
    BODY_TOKENS = 128

    def __init__(self, *paths, run=True):
        super().__init__(*paths, run=run)
        self.tokenizer.enable_truncation(max_length=256, strategy="only_first")
        self.plain = Tokenizer.from_file(paths[1])
        self.plain.no_padding()
        self.plain.no_truncation()

    def encode(self, title, body, labels):
        """What it reads: the text once with each option label."""
        start = self.plain.encode(body, add_special_tokens=False).ids[:self.BODY_TOKENS]
        text = (title + "\n" + self.plain.decode(start, skip_special_tokens=True)).strip()
        return [self.tokenizer.encode(text, lab) for lab in labels]

    def __call__(self, title, body, labels):
        """Probability of each option label being the Main place."""
        return self.answers(np.array([self.logits(encoding)[0] for encoding in self.encode(title, body, labels)]))

    answers = staticmethod(softmax)
