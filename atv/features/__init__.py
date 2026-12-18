"""内置功能注册表。"""
from __future__ import annotations

from typing import List

from ..api import Feature
from .audio_adjust import AudioAdjustFeature
from .compress import CompressFeature
from .concat import ConcatFeature
from .convert import ConvertFeature
from .custom import CustomFeature
from .extract_audio import ExtractAudioFeature
from .frames import FramesFeature
from .gif import GifFeature
from .image_to_video import ImageToVideoFeature
from .mux import MuxFeature
from .resize import ResizeFeature
from .speed import SpeedFeature
from .subtitle import SubtitleFeature
from .trim import TrimFeature
from .watermark import WatermarkFeature


def builtin_features() -> List[Feature]:
    return [
        ConvertFeature(),
        CompressFeature(),
        TrimFeature(),
        ConcatFeature(),
        ExtractAudioFeature(),
        MuxFeature(),
        ResizeFeature(),
        WatermarkFeature(),
        SubtitleFeature(),
        GifFeature(),
        FramesFeature(),
        ImageToVideoFeature(),
        AudioAdjustFeature(),
        SpeedFeature(),
        CustomFeature(),
    ]
