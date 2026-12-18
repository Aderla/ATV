"""ATV 额外功能模板（文件名以 _ 开头，不会被自动加载）。

要新增一个“额外功能”：
1. 复制本文件为 plugins/你的功能.py（不要用 _ 开头）；
2. 修改 id / name / fields / build_tasks；
3. 在界面左下角点击“重新加载扩展”，或重启 ATV。

插件只应依赖 atv.api 中公开的接口，后续 ATV 升级会尽量保持兼容。
如果需要执行非 FFmpeg 的文件操作，请参考 plugins/mp4_rescue.py 中的
build_python_task() 用法。
"""
from __future__ import annotations

from pathlib import Path
from typing import Any, Dict, List, Optional

from atv.api import (
    API_VERSION, Feature, FeatureContext, FileField, Section, TaskSpec,
    build_task, claim_output, output_for,
)

API_VERSION = 1
NAME = "示例扩展"


class MuteVideoFeature(Feature):
    """一个完整可用的示例：批量去掉视频音轨。"""

    id = "extra_example_mute"          # 全局唯一，建议加前缀
    name = "示例：批量静音"
    summary = "删除视频中的音轨，视频流直接复制"
    category = "extra"                 # 额外功能固定为 extra
    group = "额外功能"
    order = 100
    version = "1.0"
    author = "你的名字"

    fields = [
        Section("输入"),
        FileField("inputs", "视频文件", mode="open", multiple=True, required=True,
                  filetypes=[("视频", "*.mp4 *.mov *.mkv *.avi *.webm"),
                             ("所有文件", "*.*")]),
        FileField("out_dir", "输出文件夹", mode="dir",
                  help="留空则输出到源文件旁边。"),
    ]

    def validate(self, values: Dict[str, Any]) -> Optional[str]:
        error = super().validate(values)
        if error:
            return error
        for path in values.get("inputs") or []:
            if not Path(path).is_file():
                return f"文件不存在：{path}"
        return None

    def build_tasks(self, ctx: FeatureContext,
                    values: Dict[str, Any]) -> List[TaskSpec]:
        tasks: List[TaskSpec] = []
        used: set = set()
        for index, source in enumerate(values.get("inputs") or []):
            info = ctx.probe(source)
            output = claim_output(
                output_for(source, str(values.get("out_dir") or ""), "_mute", "mp4"),
                used)
            args = [
                "-i", source,
                "-map", "0:v:0",       # 只保留第一条视频流
                "-c:v", "copy",        # 不重编码，速度快、无损
                "-an",                 # 去掉音频
                "-movflags", "+faststart",
            ]
            tasks.append(build_task(
                args, output,
                title=f"{index + 1}/{len(values.get('inputs') or [])} · {Path(source).name}",
                duration=info.duration if info.ok else None,
            ))
        return tasks


FEATURES = [MuteVideoFeature()]
