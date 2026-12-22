import logging
import threading
from importlib.metadata import PackageNotFoundError, version
from pathlib import Path

import cv2
import numpy as np
from cv2 import createCLAHE
from PIL import Image
from rapidocr import EngineType, LangDet, LangRec, ModelType, OCRVersion, RapidOCR
from rapidocr.utils.output import RapidOCROutput

from utils.singletonmeta import SingletonMeta

# 相对仓库根的配置路径。必须用 '/'：写成 `r"assets\config\default_rapidocr.yaml"` 时
# 只有 Windows 会把它当路径分隔符，其它平台是一个带反斜杠的文件名 ⇒ 永远找不到文件，
# 而 rapidocr 在 config_path 不存在时**静默**回落自带的默认配置
# （EngineConfig.onnxruntime.intra_op_num_threads: -1 = 用满全部核）。
OCR_CONFIG_PATH = Path("assets/config/default_rapidocr.yaml")

_VISRES_CACHE_LOCK = threading.Lock()


class _RapidOCR341(RapidOCR):
    def preprocess_img(self, ori_img):
        # 3.4.1 先缩长边再放大短边时只保留最后一次比例，需按最终尺寸还原坐标。
        resized, record = super().preprocess_img(ori_img)
        record["preprocess"]["ratio_h"] = ori_img.shape[0] / resized.shape[0]
        record["preprocess"]["ratio_w"] = ori_img.shape[1] / resized.shape[1]
        return resized, record


def _pad_text_crop(gray: np.ndarray) -> tuple[np.ndarray, int]:
    """给贴边的局部文字留出检测空间。整屏和长条截图保持原尺寸。"""
    height, width = gray.shape
    if height > 128 or width > 512:
        return gray, 0

    border = np.concatenate((gray[0], gray[-1], gray[:, 0], gray[:, -1]))
    # 过厚的边框会降低小字的有效放大倍率。已有纯色背景的框只需隔开边界。
    if height < 30:
        pad = 2
    elif border.std() < 2:
        pad = 1
    else:
        pad = 16
    padded = cv2.copyMakeBorder(gray, pad, pad, pad, pad, cv2.BORDER_CONSTANT, value=int(border.mean()))
    return padded, pad


class _CachedFontOmegaConf:
    """为 rapidocr.utils.vis_res 缓存 FONT_YAML_PATH 的 OmegaConf.load 结果，其余调用透传。"""

    def __init__(self, real_omegaconf, font_yaml_path: Path, cached_cfg):
        self._real = real_omegaconf
        self._font_yaml_path = font_yaml_path
        self._cached_cfg = cached_cfg

    def load(self, file_, *args, **kwargs):
        if not args and not kwargs and (file_ is self._font_yaml_path or file_ == self._font_yaml_path):
            return self._cached_cfg
        return self._real.load(file_, *args, **kwargs)

    def __getattr__(self, name: str):
        return getattr(self._real, name)


def _install_visres_font_cache(logger: logging.Logger) -> None:
    """缓存 rapidocr.utils.vis_res 中 default_models.yaml 的 OmegaConf.load 结果。

    rapidocr 3.4.1 每次检出文本都会在 TextRecOutput 与 RapidOCROutput 各实例化一次 VisRes，
    每次 __init__ 都会执行 OmegaConf.load(FONT_YAML_PATH)（单次 OCR 额外耗 ~65 ms）。
    这里不修改 VisRes.__init__，仅在 vis_res 模块命名空间内代理 OmegaConf.load，
    保留未来版本新增参数/属性的兼容性；若内部结构变化则记日志并回退默认行为。
    """
    with _VISRES_CACHE_LOCK:
        try:
            from rapidocr.utils import vis_res as vis_res_mod
        except Exception as e:
            logger.warning(f"无法导入 rapidocr.utils.vis_res，跳过字体配置缓存: {e}")
            return

        real_omegaconf = getattr(vis_res_mod, "OmegaConf", None)
        font_yaml_path = getattr(vis_res_mod, "FONT_YAML_PATH", None)
        if isinstance(real_omegaconf, _CachedFontOmegaConf):
            return
        if real_omegaconf is None or font_yaml_path is None or not callable(getattr(real_omegaconf, "load", None)):
            logger.warning("rapidocr.utils.vis_res 结构已变化，跳过字体配置缓存")
            return

        try:
            cached_cfg = real_omegaconf.load(font_yaml_path)
            if callable(getattr(real_omegaconf, "set_readonly", None)):
                real_omegaconf.set_readonly(cached_cfg, True)
        except Exception as e:
            logger.warning(f"预加载 rapidocr 字体配置失败，跳过字体配置缓存: {e}")
            return

        vis_res_mod.OmegaConf = _CachedFontOmegaConf(real_omegaconf, font_yaml_path, cached_cfg)


class OCR(metaclass=SingletonMeta):
    def __init__(self, logger: logging.Logger):
        self.logger = logger
        engine_cls = RapidOCR
        try:
            if version("rapidocr") == "3.4.1":
                _install_visres_font_cache(logger)
                engine_cls = _RapidOCR341
        except PackageNotFoundError:
            logger.warning("无法确定 RapidOCR 版本，跳过 3.4.1 专用兼容处理")
        config_path = str(OCR_CONFIG_PATH) if OCR_CONFIG_PATH.is_file() else None
        if config_path is None:
            # 找不到就明确说出来：静默回落会让 CPU 占用翻几倍且无从察觉。
            logger.warning(f"未找到 OCR 配置 {OCR_CONFIG_PATH}，改用 rapidocr 默认配置（线程数不受限）")
        self.engine = engine_cls(
            params={
                "Det.engine_type": EngineType.ONNXRUNTIME,
                "Det.lang_type": LangDet.CH,
                "Det.model_type": ModelType.MOBILE,
                "Det.ocr_version": OCRVersion.PPOCRV4,
                "Rec.engine_type": EngineType.ONNXRUNTIME,
                "Rec.lang_type": LangRec.CH,
                "Rec.model_type": ModelType.MOBILE,
                "Rec.ocr_version": OCRVersion.PPOCRV4,
            },
            config_path=config_path,
        )

    def run(self, image: Image.Image | np.ndarray | str) -> RapidOCROutput:
        """执行OCR识别，支持Image对象、文件路径和np.ndarray对象"""
        try:
            if isinstance(image, str):
                with Image.open(image) as image_file:
                    image_array = np.array(image_file)
            elif isinstance(image, Image.Image):
                image_array = np.array(image)
            elif isinstance(image, np.ndarray):
                image_array = image
            else:
                image_array = np.array(image)

            if image_array.ndim == 2:
                img_cv_gray = image_array
            elif image_array.ndim == 3:
                channel_count = image_array.shape[2]
                if channel_count == 1:
                    img_cv_gray = image_array[:, :, 0]
                elif channel_count == 3:
                    img_cv = cv2.cvtColor(image_array, cv2.COLOR_RGB2BGR)
                    img_cv_gray = cv2.cvtColor(img_cv, cv2.COLOR_BGR2GRAY)
                elif channel_count == 4:
                    img_cv = cv2.cvtColor(image_array, cv2.COLOR_RGBA2BGR)
                    img_cv_gray = cv2.cvtColor(img_cv, cv2.COLOR_BGR2GRAY)
                else:
                    raise ValueError(f"不支持的图像通道数: {channel_count}")
            else:
                raise ValueError(f"不支持的图像维度: {image_array.ndim}")

            # 自适应均衡化(均值化后更亮)
            clahe = createCLAHE(clipLimit=2.0, tileGridSize=(8, 8))
            padded, pad = _pad_text_crop(img_cv_gray)
            processed_image = clahe.apply(padded)
            results = self.engine(processed_image)
            if pad and results.boxes is not None:
                # 调用方按原图计算点击位置，检测框和可视化底图都要去掉补边。
                height, width = img_cv_gray.shape
                np.clip(results.boxes - pad, 0, (width - 1, height - 1), out=results.boxes)
                if results.img is not None:
                    results.img = results.img[pad:-pad, pad:-pad]
            self.log_results(results)
            return results
        except Exception as e:
            self.logger.error(e)
            return RapidOCROutput()

    def log_results(self, ocr_results: RapidOCROutput) -> None:
        """记录OCR识别记录"""
        self.logger.debug(f"OCR识别结果：{ocr_results.txts}")
