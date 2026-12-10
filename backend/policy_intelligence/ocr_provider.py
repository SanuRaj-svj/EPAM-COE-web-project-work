import importlib
import math
from pathlib import Path
from statistics import fmean
from tempfile import TemporaryDirectory
from typing import Protocol

from pydantic import BaseModel, Field


class OCRProviderError(Exception):
    pass


class OCRProviderNotConfiguredError(OCRProviderError):
    pass


class OCRProviderConfigurationError(OCRProviderError):
    pass


class OCRRecognitionError(OCRProviderError):
    pass


class OCRRecognitionResult(BaseModel):
    text: str
    confidence: float | None = Field(default=None, ge=0.0, le=1.0)


class OCRProvider(Protocol):
    provider_name: str

    def recognize(
        self,
        image: bytes,
        *,
        page_number: int,
    ) -> OCRRecognitionResult:
        """Recognize text from one rendered PDF page."""


class PaddleOCRProvider:
    provider_name = "paddle"

    def __init__(self, *, language: str = "en", device: str = "cpu", engine=None):
        self.language = language
        self.device = device
        self._engine = engine

    def _get_engine(self):
        if self._engine is not None:
            return self._engine

        try:
            paddleocr = importlib.import_module("paddleocr")
        except ImportError as exc:
            raise OCRProviderNotConfiguredError(
                "PaddleOCR is unavailable. Install the project OCR dependencies."
            ) from exc

        try:
            self._engine = paddleocr.PaddleOCR(
                lang=self.language,
                device=self.device,
                use_doc_orientation_classify=True,
                use_doc_unwarping=False,
                use_textline_orientation=True,
            )
        except ImportError as exc:
            raise OCRProviderNotConfiguredError(
                "PaddleOCR could not load its configured runtime."
            ) from exc
        except Exception as exc:
            raise OCRProviderConfigurationError(
                "PaddleOCR could not be initialized."
            ) from exc
        return self._engine

    @staticmethod
    def _value(result, key, default=None):
        try:
            return result[key]
        except (KeyError, TypeError, IndexError):
            return default

    def recognize(self, image: bytes, *, page_number: int) -> OCRRecognitionResult:
        if not image:
            raise OCRRecognitionError("OCR received an empty rendered page.")

        try:
            with TemporaryDirectory(prefix="policy_ocr_") as temporary_directory:
                image_path = Path(temporary_directory) / f"page_{page_number}.png"
                image_path.write_bytes(image)
                predictions = self._get_engine().predict(str(image_path))
        except OCRProviderError:
            raise
        except Exception as exc:
            raise OCRRecognitionError(
                f"OCR failed while processing page {page_number}."
            ) from exc

        if not isinstance(predictions, (list, tuple)):
            raise OCRRecognitionError("PaddleOCR returned an unsupported result.")

        recognized_lines = []
        confidence_scores = []
        confidence_available = True
        for prediction in predictions:
            texts = self._value(prediction, "rec_texts", [])
            scores = self._value(prediction, "rec_scores", [])
            if texts is None:
                texts = []
            if scores is None:
                scores = []
            try:
                texts = list(texts)
                scores = list(scores)
            except TypeError as exc:
                raise OCRRecognitionError(
                    "PaddleOCR returned malformed recognition data."
                ) from exc

            if scores and len(scores) != len(texts):
                confidence_available = False
            for index, value in enumerate(texts):
                text = str(value).strip()
                if not text:
                    continue
                recognized_lines.append(text)
                if not scores or len(scores) != len(texts):
                    confidence_available = False
                    continue
                try:
                    score = float(scores[index])
                except (TypeError, ValueError) as exc:
                    raise OCRRecognitionError(
                        "PaddleOCR returned an invalid confidence score."
                    ) from exc
                if not math.isfinite(score) or not 0.0 <= score <= 1.0:
                    raise OCRRecognitionError(
                        "PaddleOCR returned an out-of-range confidence score."
                    )
                confidence_scores.append(score)

        confidence = (
            fmean(confidence_scores)
            if confidence_available and confidence_scores
            else None
        )
        return OCRRecognitionResult(
            text="\n".join(recognized_lines),
            confidence=confidence,
        )


def configured_ocr_provider():
    from django.conf import settings

    provider_name = settings.POLICY_OCR_PROVIDER.strip().lower()
    if provider_name in {"", "none", "disabled"}:
        return None
    if provider_name != "paddle":
        raise OCRProviderConfigurationError(
            f"Unsupported policy OCR provider: {provider_name}."
        )
    return PaddleOCRProvider(
        language=settings.POLICY_OCR_LANG,
        device=settings.POLICY_OCR_DEVICE,
    )
