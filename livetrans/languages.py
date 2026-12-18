"""Language metadata for source recognition, translation and subtitle fonts.

Whisper can recognise about a hundred languages; the UI / prompt / font
helpers here make the rest of the app language-agnostic.
"""

from __future__ import annotations

from dataclasses import dataclass

# Whisper language codes -> (Chinese name, English name).
# Order / spelling follows openai/whisper's tokenizer LANGUAGES table.
LANGUAGE_NAMES: dict[str, tuple[str, str]] = {
    "af": ("南非荷兰语", "Afrikaans"),
    "am": ("阿姆哈拉语", "Amharic"),
    "ar": ("阿拉伯语", "Arabic"),
    "as": ("阿萨姆语", "Assamese"),
    "az": ("阿塞拜疆语", "Azerbaijani"),
    "ba": ("巴什基尔语", "Bashkir"),
    "be": ("白俄罗斯语", "Belarusian"),
    "bg": ("保加利亚语", "Bulgarian"),
    "bn": ("孟加拉语", "Bengali"),
    "bo": ("藏语", "Tibetan"),
    "br": ("布列塔尼语", "Breton"),
    "bs": ("波斯尼亚语", "Bosnian"),
    "ca": ("加泰罗尼亚语", "Catalan"),
    "cs": ("捷克语", "Czech"),
    "cy": ("威尔士语", "Welsh"),
    "da": ("丹麦语", "Danish"),
    "de": ("德语", "German"),
    "el": ("希腊语", "Greek"),
    "en": ("英语", "English"),
    "es": ("西班牙语", "Spanish"),
    "et": ("爱沙尼亚语", "Estonian"),
    "eu": ("巴斯克语", "Basque"),
    "fa": ("波斯语", "Persian"),
    "fi": ("芬兰语", "Finnish"),
    "fo": ("法罗语", "Faroese"),
    "fr": ("法语", "French"),
    "gl": ("加利西亚语", "Galician"),
    "gu": ("古吉拉特语", "Gujarati"),
    "ha": ("豪萨语", "Hausa"),
    "haw": ("夏威夷语", "Hawaiian"),
    "he": ("希伯来语", "Hebrew"),
    "hi": ("印地语", "Hindi"),
    "hr": ("克罗地亚语", "Croatian"),
    "ht": ("海地克里奥尔语", "Haitian Creole"),
    "hu": ("匈牙利语", "Hungarian"),
    "hy": ("亚美尼亚语", "Armenian"),
    "id": ("印度尼西亚语", "Indonesian"),
    "is": ("冰岛语", "Icelandic"),
    "it": ("意大利语", "Italian"),
    "ja": ("日语", "Japanese"),
    "jw": ("爪哇语", "Javanese"),
    "ka": ("格鲁吉亚语", "Georgian"),
    "kk": ("哈萨克语", "Kazakh"),
    "km": ("高棉语", "Khmer"),
    "kn": ("卡纳达语", "Kannada"),
    "ko": ("韩语", "Korean"),
    "la": ("拉丁语", "Latin"),
    "lb": ("卢森堡语", "Luxembourgish"),
    "ln": ("林加拉语", "Lingala"),
    "lo": ("老挝语", "Lao"),
    "lt": ("立陶宛语", "Lithuanian"),
    "lv": ("拉脱维亚语", "Latvian"),
    "mg": ("马尔加什语", "Malagasy"),
    "mi": ("毛利语", "Maori"),
    "mk": ("马其顿语", "Macedonian"),
    "ml": ("马拉雅拉姆语", "Malayalam"),
    "mn": ("蒙古语", "Mongolian"),
    "mr": ("马拉地语", "Marathi"),
    "ms": ("马来语", "Malay"),
    "mt": ("马耳他语", "Maltese"),
    "my": ("缅甸语", "Myanmar"),
    "ne": ("尼泊尔语", "Nepali"),
    "nl": ("荷兰语", "Dutch"),
    "nn": ("新挪威语", "Nynorsk"),
    "no": ("挪威语", "Norwegian"),
    "oc": ("奥克语", "Occitan"),
    "pa": ("旁遮普语", "Punjabi"),
    "pl": ("波兰语", "Polish"),
    "ps": ("普什图语", "Pashto"),
    "pt": ("葡萄牙语", "Portuguese"),
    "ro": ("罗马尼亚语", "Romanian"),
    "ru": ("俄语", "Russian"),
    "sa": ("梵语", "Sanskrit"),
    "sd": ("信德语", "Sindhi"),
    "si": ("僧伽罗语", "Sinhala"),
    "sk": ("斯洛伐克语", "Slovak"),
    "sl": ("斯洛文尼亚语", "Slovenian"),
    "sn": ("绍纳语", "Shona"),
    "so": ("索马里语", "Somali"),
    "sq": ("阿尔巴尼亚语", "Albanian"),
    "sr": ("塞尔维亚语", "Serbian"),
    "su": ("巽他语", "Sundanese"),
    "sv": ("瑞典语", "Swedish"),
    "sw": ("斯瓦希里语", "Swahili"),
    "ta": ("泰米尔语", "Tamil"),
    "te": ("泰卢固语", "Telugu"),
    "tg": ("塔吉克语", "Tajik"),
    "th": ("泰语", "Thai"),
    "tk": ("土库曼语", "Turkmen"),
    "tl": ("他加禄语", "Tagalog"),
    "tr": ("土耳其语", "Turkish"),
    "tt": ("鞑靼语", "Tatar"),
    "uk": ("乌克兰语", "Ukrainian"),
    "ur": ("乌尔都语", "Urdu"),
    "uz": ("乌兹别克语", "Uzbek"),
    "vi": ("越南语", "Vietnamese"),
    "yi": ("意第绪语", "Yiddish"),
    "yo": ("约鲁巴语", "Yoruba"),
    "yue": ("粤语", "Cantonese"),
    "zh": ("中文", "Chinese"),
}

SOURCE_CODES: tuple[str, ...] = tuple(LANGUAGE_NAMES)


@dataclass(frozen=True)
class TargetLanguage:
    code: str
    name: str  # Chinese display name
    native: str  # name in the language itself
    prompt_name: str  # how the LLM prompt refers to it


# Curated translation targets (DeepSeek / Google both accept these codes).
_TARGET_DEFS: tuple[tuple[str, str, str, str], ...] = (
    ("zh-CN", "简体中文", "简体中文", "简体中文"),
    ("zh-TW", "繁体中文（台湾）", "繁體中文", "繁体中文（台湾）"),
    ("zh-HK", "繁体中文（香港）", "繁體中文", "繁体中文（香港）"),
    ("en", "英语", "English", "英语"),
    ("ja", "日语", "日本語", "日语"),
    ("ko", "韩语", "한국어", "韩语"),
    ("fr", "法语", "Français", "法语"),
    ("de", "德语", "Deutsch", "德语"),
    ("es", "西班牙语", "Español", "西班牙语"),
    ("pt", "葡萄牙语", "Português", "葡萄牙语"),
    ("pt-BR", "葡萄牙语（巴西）", "Português (Brasil)", "巴西葡萄牙语"),
    ("it", "意大利语", "Italiano", "意大利语"),
    ("ru", "俄语", "Русский", "俄语"),
    ("ar", "阿拉伯语", "العربية", "阿拉伯语"),
    ("vi", "越南语", "Tiếng Việt", "越南语"),
    ("id", "印度尼西亚语", "Bahasa Indonesia", "印度尼西亚语"),
    ("ms", "马来语", "Bahasa Melayu", "马来语"),
    ("tr", "土耳其语", "Türkçe", "土耳其语"),
    ("nl", "荷兰语", "Nederlands", "荷兰语"),
    ("pl", "波兰语", "Polski", "波兰语"),
    ("uk", "乌克兰语", "Українська", "乌克兰语"),
    ("sv", "瑞典语", "Svenska", "瑞典语"),
    ("da", "丹麦语", "Dansk", "丹麦语"),
    ("fi", "芬兰语", "Suomi", "芬兰语"),
    ("no", "挪威语", "Norsk", "挪威语"),
    ("cs", "捷克语", "Čeština", "捷克语"),
    ("ro", "罗马尼亚语", "Română", "罗马尼亚语"),
    ("el", "希腊语", "Ελληνικά", "希腊语"),
    ("he", "希伯来语", "עברית", "希伯来语"),
    ("fa", "波斯语", "فارسی", "波斯语"),
    ("ur", "乌尔都语", "اردو", "乌尔都语"),
    ("sw", "斯瓦希里语", "Kiswahili", "斯瓦希里语"),
)

TARGETS: dict[str, TargetLanguage] = {
    code: TargetLanguage(code, name, native, prompt) for code, name, native, prompt in _TARGET_DEFS
}
TARGET_CODES: tuple[str, ...] = tuple(TARGETS)


def _build_aliases() -> dict[str, str]:
    aliases: dict[str, str] = {}
    for code, target in TARGETS.items():
        for value in (code, code.lower(), target.name.lower(), target.native.lower()):
            aliases.setdefault(value, code)
    aliases.update(
        {
            "zh": "zh-CN",
            "zh-hans": "zh-CN",
            "zh-sg": "zh-CN",
            "cn": "zh-CN",
            "chinese": "zh-CN",
            "中文": "zh-CN",
            "简体": "zh-CN",
            "zh-hant": "zh-TW",
            "tw": "zh-TW",
            "traditional chinese": "zh-TW",
            "繁體中文": "zh-TW",
            "zh-tw": "zh-TW",
            "hk": "zh-HK",
            "en-us": "en",
            "en-gb": "en",
            "english": "en",
            "英文": "en",
            "jp": "ja",
            "japanese": "ja",
            "日本語": "ja",
            "日本语": "ja",
            "kr": "ko",
            "korean": "ko",
            "韓語": "ko",
            "韩文": "ko",
            "fr-fr": "fr",
            "french": "fr",
            "français": "fr",
            "de-de": "de",
            "german": "de",
            "deutsch": "de",
            "es-es": "es",
            "spanish": "es",
            "español": "es",
            "pt-pt": "pt",
            "portuguese": "pt",
            "português": "pt",
            "italian": "it",
            "italiano": "it",
            "russian": "ru",
            "русский": "ru",
            "arabic": "ar",
            "hindi": "hi",
            "thai": "th",
            "vietnamese": "vi",
            "tiếng việt": "vi",
            "indonesian": "id",
            "turkish": "tr",
            "türkçe": "tr",
            "dutch": "nl",
            "polish": "pl",
            "polski": "pl",
            "ukrainian": "uk",
            "svenska": "sv",
            "danske": "da",
            "suomi": "fi",
            "norsk": "no",
            "čeština": "cs",
            "română": "ro",
            "ελληνικά": "el",
            "עברית": "he",
            "فارسی": "fa",
            "বাংলা": "bn",
            "தமிழ்": "ta",
            "اردو": "ur",
            "kiswahili": "sw",
        }
    )
    return aliases


_TARGET_ALIASES = _build_aliases()

_SOURCE_ALIASES: dict[str, str] = {}
for _code, (_zh, _en) in LANGUAGE_NAMES.items():
    _SOURCE_ALIASES[_code] = _code
    _SOURCE_ALIASES[_en.lower()] = _code
    _SOURCE_ALIASES[_zh.lower()] = _code
_SOURCE_ALIASES.update(
    {
        "japanese": "ja",
        "jp": "ja",
        "日本語": "ja",
        "日本语": "ja",
        "english": "en",
        "chinese": "zh",
        "mandarin": "zh",
        "korean": "ko",
        "한국어": "ko",
        "french": "fr",
        "français": "fr",
        "german": "de",
        "deutsch": "de",
        "spanish": "es",
        "español": "es",
        "portuguese": "pt",
        "português": "pt",
        "italian": "it",
        "italiano": "it",
        "russian": "ru",
        "русский": "ru",
        "arabic": "ar",
        "hindi": "hi",
        "thai": "th",
        "vietnamese": "vi",
        "tiếng việt": "vi",
        "indonesian": "id",
        "turkish": "tr",
        "türkçe": "tr",
        "dutch": "nl",
        "polish": "pl",
        "ukrainian": "uk",
        "cantonese": "yue",
        "粤语": "yue",
    }
)


def normalize_source_lang(value: str | None) -> str:
    """Return a Whisper language code or ``"auto"``."""
    raw = (value or "auto").strip()
    if not raw or raw.lower() == "auto":
        return "auto"
    key = raw.lower().replace("_", "-")
    if key in _SOURCE_ALIASES:
        return _SOURCE_ALIASES[key]
    base = key.split("-")[0]
    if base in _SOURCE_ALIASES:
        return _SOURCE_ALIASES[base]
    raise ValueError(
        f"不支持的源语言：{value!r}。用 run.bat --list-languages 查看可用代码"
    )


def normalize_target(value: str | None) -> str:
    """Return a canonical target code, e.g. ``zh-CN`` / ``en`` / ``ja``."""
    raw = (value or "").strip()
    if not raw:
        return "zh-CN"
    key = raw.lower().replace("_", "-")
    if key in _TARGET_ALIASES:
        return _TARGET_ALIASES[key]
    raise ValueError(
        f"不支持的目标语言：{value!r}。用 run.bat --list-languages 查看可用代码"
    )


def source_label(code: str | None) -> str:
    """Chinese display name for a Whisper language code."""
    if not code:
        return "外语"
    return LANGUAGE_NAMES.get(code, (code, code))[0]


def source_label_en(code: str | None) -> str:
    if not code:
        return "Foreign"
    return LANGUAGE_NAMES.get(code, (code, code))[1]


def target_prompt_name(code: str) -> str:
    """Name handed to the translation model, e.g. ``简体中文`` or ``英语（English）``."""
    target = TARGETS.get(code)
    if target is None:
        return code
    if target.native.lower() == target.name.lower():
        return target.name
    return f"{target.name}（{target.native}）"


def target_label(code: str) -> str:
    target = TARGETS.get(code)
    return target.name if target else code


def target_native(code: str) -> str:
    target = TARGETS.get(code)
    return target.native if target else code


def detect_script(text: str) -> str:
    """Guess the dominant writing system so the renderer can pick a font."""
    if not text:
        return "latin"
    for ch in text:
        cp = ord(ch)
        if 0x3040 <= cp <= 0x30FF or 0x31F0 <= cp <= 0x31FF:
            return "ja"  # kana is a decisive hint for Japanese
    for ch in text:
        cp = ord(ch)
        if 0xAC00 <= cp <= 0xD7AF or 0x1100 <= cp <= 0x11FF or 0x3130 <= cp <= 0x318F:
            return "ko"
        if 0x0E00 <= cp <= 0x0E7F:
            return "th"
        if 0x0900 <= cp <= 0x097F:
            return "hi"
        if 0x0600 <= cp <= 0x06FF or 0x0750 <= cp <= 0x077F or 0x08A0 <= cp <= 0x08FF:
            return "ar"
    for ch in text:
        cp = ord(ch)
        if 0x4E00 <= cp <= 0x9FFF or 0x3400 <= cp <= 0x4DBF:
            return "zh"
    for ch in text:
        cp = ord(ch)
        if 0x0370 <= cp <= 0x03FF:
            return "greek"
        if 0x0400 <= cp <= 0x04FF:
            return "cyrillic"
        if 0x0590 <= cp <= 0x05FF:
            return "hebrew"
    return "latin"


def list_languages() -> str:
    """Human readable list for --list-languages."""
    lines = ["翻译目标（--to）："]
    row = []
    for code in TARGET_CODES:
        row.append(f"{code:<6} {TARGETS[code].name}")
        if len(row) == 3:
            lines.append("  " + "   ".join(row))
            row = []
    if row:
        lines.append("  " + "   ".join(row))
    lines.append("")
    lines.append("识别源语言（--lang，默认 auto 自动识别，共 %d 种）：" % len(SOURCE_CODES))
    row = []
    for code in SOURCE_CODES:
        row.append(f"{code:<3} {LANGUAGE_NAMES[code][0]}")
        if len(row) == 5:
            lines.append("  " + "  ".join(row))
            row = []
    if row:
        lines.append("  " + "  ".join(row))
    return "\n".join(lines)
