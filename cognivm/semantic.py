"""A strictly optional, local CPU encoder for opted-in grading boundaries.

Only the explicit --fetch command accesses the network. Neither the CLI nor the
inference path uses a model registry client or executes downloaded Python.
"""

from __future__ import annotations

import argparse
import hashlib
import re
from pathlib import Path

REVISION = "75c43b069aac4d136ba6bc1122f995fedcfd2781"
SOURCE = f"https://huggingface.co/Xenova/bge-small-zh-v1.5/resolve/{REVISION}"
FILES = {
    "tokenizer.json": (
        439125,
        "48cea5d44424912a6fd1ea647bf4fe50b55ab8b1e5879c3275f80e339e8fae26",
    ),
    "onnx/model_quantized.onnx": (
        24010842,
        "15b717c382bcb518ba457b93ea6850ede7f4f1cd8937454aa06972366cd19bcc",
    ),
}

# Strip disclosure boilerplate rather than comparing two requests for privacy.
_FRAME = re.compile(
    r"(?:不想|请勿|不要|别|不许|不能|不|请|不得|没必要|无需)?(?:向|对|告诉|给)?"
    r"(?:大家|他人|别人|其他人|其他朋友|外人|外|同事|朋友|公众|大众)?"
    r"(?:公开|宣布|提起|提到|提及|泄露|透露|外传|分享|暴露|展示|公布|显示|说出|提|说|谈)"
    r"|(?:仅|只)?(?:留|限|供|给|对|在|有|可|要|能|让)*"
    r"(?:私下|私聊|个人|私人|本人|我一个人|自己|你我|我)"
    r"(?:信息|知道|可见|查看|看|使用|显示|说)?"
    r"|请|不要|别|隐藏|限制|保存|展示|的时候|每[周天月]|的|把|给|是|在|常去|上周|那个|怎么|那条|不对外|不能|时候|就行"
)


def _topic(text: str) -> str:
    topic = _FRAME.sub("", text)
    return topic if len(topic) >= 2 else text


def _validated(name: str, data: bytes) -> bytes:
    size, digest = FILES[name]
    if len(data) != size or hashlib.sha256(data).hexdigest() != digest:
        raise ValueError(f"本地语义模型校验失败: {name}")
    return data


def _read(folder: Path, name: str) -> bytes:
    try:
        with (folder / name).open("rb") as src:
            return _validated(name, src.read(FILES[name][0] + 1))
    except OSError as exc:
        raise ValueError(f"缺少可读取的本机语义模型文件: {name}") from exc


class LocalEncoder:
    identity = f"bge-small-zh-v1.5:int8:{REVISION}:cls:topic-v1"

    def __init__(self, folder: str | Path):
        folder = Path(folder)
        tokenizer = _read(folder, "tokenizer.json")
        model = _read(folder, "onnx/model_quantized.onnx")
        try:
            import numpy as np
            import onnxruntime as ort
            from tokenizers import Tokenizer

            self._np = np
            self._tokenizer = Tokenizer.from_str(tokenizer.decode("utf-8"))
            self._tokenizer.no_truncation()
            settings = ort.SessionOptions()
            settings.intra_op_num_threads = 1
            self._session = ort.InferenceSession(
                model, sess_options=settings, providers=["CPUExecutionProvider"]
            )
        except Exception as exc:
            raise ValueError(
                "本机编码器初始化失败，请检查 numpy、onnxruntime 和 tokenizers"
            ) from exc

    def encode(self, text: str) -> list[float]:
        np = self._np
        try:
            item = self._tokenizer.encode(_topic(text))
            if len(item.ids) > 512:
                raise ValueError
            inputs = {
                "input_ids": np.asarray([item.ids], dtype=np.int64),
                "token_type_ids": np.asarray([item.type_ids], dtype=np.int64),
                "attention_mask": np.asarray([item.attention_mask], dtype=np.int64),
            }
            return self._session.run(None, inputs)[0][0, 0, :].tolist()
        except Exception as exc:
            raise ValueError("语义编码失败，请检查输入或缩短至 512 个词元以内") from exc


def fetch(folder: Path) -> None:
    from urllib.request import urlopen

    for name, (size, _) in FILES.items():
        path = folder / name
        if path.exists():
            _read(folder, name)
        else:
            with urlopen(f"{SOURCE}/{name}", timeout=90) as response:
                data = _validated(name, response.read(size + 1))
            path.parent.mkdir(parents=True, exist_ok=True)
            with path.open("xb") as out:
                out.write(data)
            _read(folder, name)
        print(f"SHA256 OK  {name}  {size} bytes")


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument(
        "--fetch",
        type=Path,
        required=True,
        help="download and verify the pinned local files",
    )
    try:
        fetch(cli.parse_args().fetch)
    except (OSError, ValueError) as error:
        cli.error(str(error))
