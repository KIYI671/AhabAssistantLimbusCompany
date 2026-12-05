from dataclasses import dataclass


# en 是游戏官方名称，zh 是零协会汉化的译名；AALC 的中文 OCR 也按零协会译名匹配
@dataclass(frozen=True)
class LocalizedName:
    en: str
    zh: str

    def for_language(self, language: str) -> str:
        return self.zh if language.lower().startswith("zh") else self.en
