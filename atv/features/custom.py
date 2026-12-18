"""自定义 FFmpeg 命令（进阶）。"""
from __future__ import annotations

import shlex
from pathlib import Path
from typing import Any, Dict, List, Optional

from ..api import (
    Feature, FeatureContext, FileField, Section, TaskSpec, TextAreaField,
    build_task,
)


def split_args(text: str) -> List[str]:
    if not text.strip():
        return []
    lexer = shlex.shlex(text, posix=False)
    lexer.whitespace_split = True
    lexer.commenters = ""
    tokens = list(lexer)
    out: List[str] = []
    for token in tokens:
        if len(token) >= 2 and token[0] == token[-1] and token[0] in ("'", '"'):
            token = token[1:-1]
        out.append(token)
    return out


class CustomFeature(Feature):
    id = "custom"
    name = "自定义命令"
    summary = "直接输入 FFmpeg 参数"
    group = "工具"
    order = 300
    notes = ("输入传给 ffmpeg 的参数（不需要写 ffmpeg 本身）。可以用 {input} 和 {output} "
             "引用上面选择的文件，程序会自动替换为完整路径。")

    fields = [
        Section("可选文件"),
        FileField("input", "输入文件（可选）", mode="open",
                  filetypes=[("所有文件", "*.*")],
                  help="配合参数里的 {input} 使用。"),
        FileField("output", "输出文件（可选）", mode="save",
                  filetypes=[("所有文件", "*.*")],
                  help="配合参数里的 {output} 使用，也用于执行后定位输出。"),
        Section("FFmpeg 参数"),
        TextAreaField("args", "参数", '-i {input} -c:v libx264 -crf 23 -c:a aac {output}',
                      height=5,
                      help="参数按空格分词，含空格的路径请用英文双引号包起来。"),
    ]

    def validate(self, values: Dict[str, Any]) -> Optional[str]:
        if not str(values.get("args") or "").strip():
            return "请输入 FFmpeg 参数"
        try:
            tokens = split_args(str(values.get("args") or ""))
        except ValueError as exc:
            return f"参数分词失败：{exc}"
        if not tokens:
            return "请输入 FFmpeg 参数"
        arg_text = str(values.get("args") or "")
        if "{input}" in arg_text and not str(values.get("input") or "").strip():
            return "参数里使用了 {input}，请先选择输入文件"
        if "{output}" in arg_text and not str(values.get("output") or "").strip():
            return "参数里使用了 {output}，请先选择输出文件"
        return None

    def build_tasks(self, ctx: FeatureContext, values: Dict[str, Any]) -> List[TaskSpec]:
        input_path = str(values.get("input") or "").strip()
        output_path = str(values.get("output") or "").strip()
        tokens = split_args(str(values.get("args") or ""))
        args: List[str] = []
        for token in tokens:
            if input_path:
                token = token.replace("{input}", input_path)
            if output_path:
                token = token.replace("{output}", output_path)
            args.append(token)
        duration = None
        if input_path and Path(input_path).is_file():
            info = ctx.probe(input_path)
            if info.ok:
                duration = info.duration
        return [build_task(args, output_path or None, "自定义命令", duration=duration,
                           auto_output=False)]
