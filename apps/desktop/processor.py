"""
processor.py — Wispr-Flow-style multi-stage text post-processing.

Stage 1 (Deterministic, offline, < 1ms):
  - Spoken formatting & punctuation commands ("new line", "new paragraph", "question mark", ...)
  - Filler word & stutter removal ("um", "uh", "erm", "the the", parenthetical "you know")
  - Self-correction / backtracking ("scratch that", "wait no", "actually make that", "sorry I meant")
  - Personal dictionary canonical replacements & voice snippet expansion
  - Smart capitalization, punctuation spacing, and context-aware formatting

Stage 2 (Optional AI Rewrite, if configured via Groq / OpenAI / Gemini / Ollama):
  - Semantic cleanup, punctuation, list structuring, and tone adaptation per AppContext
  - Short timeout with automatic silent fallback to Stage 1 output
"""
from __future__ import annotations

import json
import re
import urllib.error
import urllib.request
from typing import Tuple

from apps.desktop.config import config
from apps.desktop.context import AppContext
from apps.desktop.dictionary import PersonalDictionary

_dictionary = PersonalDictionary()

# Hesitation fillers removed when standalone tokens (including ", uh," parentheticals)
_FILLER_RE = re.compile(
    r"(?:,\s*\b(?:um+|uh+|uhh+|erm+|emm+|ahh*|hmm+)\b\s*,?|(?:^|(?<=\s))(?:um+|uh+|uhh+|erm+|emm+|ahh*|hmm+)[,.]?(?=\s|$))",
    flags=re.IGNORECASE,
)

# Parenthetical conversational fillers (only stripped when delimited by commas/boundaries)
_PAREN_FILLER_RE = re.compile(
    r",\s*\b(?:you know|i mean|like i said)\b\s*,",
    flags=re.IGNORECASE,
)

# Common accidental word stutters
_STUTTER_RE = re.compile(
    r"\b(i|the|a|an|we|you|they|it|is|was|are|to|in|on|of|and|but|or|so|that|this|my|for|with)\s+\1\b",
    flags=re.IGNORECASE,
)

# Spoken formatting commands
_SPOKEN_COMMANDS: list[tuple[re.Pattern[str], str]] = [
    (re.compile(r"\s*,?\s*\b(?:new paragraph|next paragraph)\b[.,]?\s*", re.IGNORECASE), "\n\n"),
    (re.compile(r"\s*,?\s*\b(?:new line|next line|line break)\b[.,]?\s*", re.IGNORECASE), "\n"),
    (re.compile(r"(?:^|\n|\s)\b(?:bullet point|new bullet)\b[:,]?\s*", re.IGNORECASE), "\n- "),
    (re.compile(r"\s*,?\s*\bquestion mark\b[.?]?", re.IGNORECASE), "?"),
    (re.compile(r"\s*,?\s*\b(?:exclamation mark|exclamation point)\b[.!]?", re.IGNORECASE), "!"),
    (re.compile(r"\s*,?\s*\bsemi-?colon\b[.;]?", re.IGNORECASE), ";"),
    (re.compile(r"\s*\bopen quote\b\s*", re.IGNORECASE), ' "'),
    (re.compile(r"\s*\bclose quote\b\s*", re.IGNORECASE), '" '),
]

# Backtracking / self-correction markers
_SCRATCH_RE = re.compile(
    r"(?P<marker>(?:,\s*|\.\s+|\s+)(?:scratch that|never\s?mind|ignore that)\b[.,!?]*\s*)",
    flags=re.IGNORECASE,
)

_CORRECTION_RE = re.compile(
    r"(?P<marker>(?:,\s*|\.\s+|\s+)(?:wait\s+no|actually\s+no|sorry,?\s*i\s+meant|i\s+meant|actually\s+make\s+(?:that|it)|make\s+(?:that|it)|correction:?)\b[.,:]*\s+)",
    flags=re.IGNORECASE,
)

# Common CLI command heads for terminal context awareness
_CLI_HEADS = {
    "git", "ls", "cd", "pwd", "cat", "grep", "rg", "find", "python", "python3",
    "pip", "npm", "npx", "pnpm", "yarn", "docker", "kubectl", "sudo", "apt",
    "systemctl", "journalctl", "curl", "wget", "ssh", "scp", "chmod", "chown",
    "mkdir", "rm", "cp", "mv", "echo", "export", "which", "htop", "ps", "kill",
    "make", "cargo", "go", "pytest", "uvicorn",
}


def _apply_backtracking(text: str) -> str:
    """
    Resolve spoken self-corrections like:
      "Meet at 2pm, scratch that, 3pm" -> "3pm" or "Meet at 3pm"
      "Send it to John, wait no, Sarah" -> "Send it to Sarah"
      "Let's go Tuesday. Scratch that. Let's go Wednesday." -> "Let's go Wednesday."
    """
    # 1. Hard reset markers ("scratch that", "never mind", "ignore that"):
    # Drops the immediately preceding sentence/clause before the marker.
    while True:
        m = _SCRATCH_RE.search(text)
        if not m:
            break
        before = text[: m.start()].rstrip()
        after = text[m.end() :].lstrip()

        # Find start of the last sentence or major clause in `before`
        boundaries = [before.rfind("."), before.rfind("!"), before.rfind("?"), before.rfind("\n")]
        last_sent_end = max(boundaries)
        if last_sent_end != -1:
            kept_prefix = before[: last_sent_end + 1].strip()
        else:
            # No sentence break — check comma boundary if there are multiple clauses
            last_comma = before.rfind(",")
            if last_comma != -1 and len(before[:last_comma].split()) >= 2:
                kept_prefix = before[:last_comma].strip()
            else:
                kept_prefix = ""

        if kept_prefix and after:
            text = f"{kept_prefix} {after}"
        elif kept_prefix:
            text = kept_prefix
        else:
            text = after

    # 2. Inline replacement markers ("wait no", "sorry I meant", "actually make that"):
    # Replaces the immediately preceding short phrase (after last comma/preposition/sentence)
    # or the preceding clause if long.
    while True:
        m = _CORRECTION_RE.search(text)
        if not m:
            break
        before = text[: m.start()].rstrip()
        after = text[m.end() :].lstrip()
        if not after:
            text = before
            break

        after_word_count = len(after.split())
        # Check last clause boundary in `before`
        clause_breaks = [
            before.rfind("."),
            before.rfind("!"),
            before.rfind("?"),
            before.rfind("\n"),
            before.rfind(","),
        ]
        last_break = max(clause_breaks)

        if after_word_count <= 4 and before:
            # Short correction (e.g. "meet at 2pm, wait no, 3pm" or "email John, sorry I meant Sarah")
            tail = before[last_break + 1 :].strip() if last_break != -1 else before
            tail_words = tail.split()
            if len(tail_words) <= after_word_count + 1 and last_break != -1:
                prefix = before[:last_break].rstrip()
                text = f"{prefix} {after}".strip() if prefix else after
            else:
                # Drop last `min(after_word_count, len(tail_words))` words from `before`
                before_words = before.split()
                drop_n = min(after_word_count, len(before_words))
                kept = " ".join(before_words[:-drop_n]).rstrip(", ")
                text = f"{kept} {after}".strip() if kept else after
        else:
            # Longer clause correction — drop from last sentence/comma break
            if last_break != -1:
                prefix = before[: last_break + 1].rstrip(",")
                text = f"{prefix} {after}".strip() if prefix else after
            else:
                text = after

    return text


def _apply_spoken_commands(text: str) -> str:
    for pattern, replacement in _SPOKEN_COMMANDS:
        text = pattern.sub(replacement, text)
    return text


def _clean_whitespace_and_punctuation(text: str) -> str:
    # Collapse spaces/tabs within each line without destroying newlines
    lines = text.splitlines(keepends=True)
    cleaned_lines: list[str] = []
    for line in lines:
        nl = ""
        if line.endswith("\n"):
            nl = "\n"
            line = line[:-1]
        line = re.sub(r"[ \t]{2,}", " ", line).strip()
        # Remove space before punctuation
        line = re.sub(r"\s+([,.;:!?])", r"\1", line)
        # Collapse duplicate punctuation like ".." or ",," (preserve "...")
        line = re.sub(r"([,;:!?])\1+", r"\1", line)
        line = re.sub(r"(?<!\.)\.\.(?!\.)", ".", line)
        # Ensure space after punctuation when followed by word char
        line = re.sub(r"([,.;:!?])([A-Za-z0-9\"])", r"\1 \2", line)
        cleaned_lines.append(line + nl)

    result = "".join(cleaned_lines)
    # Collapse 3+ newlines into 2
    result = re.sub(r"\n{3,}", "\n\n", result)
    return result.strip()


def _fix_capitalization(text: str, category: str) -> str:
    if not text:
        return text

    # Always fix English standalone pronoun "I" and contractions
    text = re.sub(r"\bi\b", "I", text)
    text = re.sub(r"\bi('(m|ve|ll|d))\b", lambda m: "I" + m.group(1), text, flags=re.IGNORECASE)

    # Preserve exact emails, URLs, or CLI-looking tokens at start
    first_token = text.split()[0]
    if "@" in first_token or "://" in first_token:
        return text

    # Terminal smart check: if single line starting with a CLI command, keep lowercase & drop trailing period
    if category == "terminal" and "\n" not in text:
        stripped = text.rstrip(".")
        words = stripped.split()
        if words and words[0].lower() in _CLI_HEADS and len(words) <= 6:
            words[0] = words[0].lower()
            return " ".join(words)

    # Capitalize start of text and after sentence endings or newlines
    def _cap_match(m: re.Match[str]) -> str:
        return m.group(1) + m.group(2).upper()

    text = re.sub(r"(^|[.!?]\s+|\n+)([a-z])", _cap_match, text)
    return text


def deterministic_process(
    raw: str,
    context: AppContext | None = None,
    cleanup_level: str | None = None,
    dictionary: PersonalDictionary | None = None,
) -> str:
    """
    Fast, deterministic local cleanup pipeline (< 1ms).
    """
    text = raw.strip()
    if not text:
        return ""

    level = (cleanup_level or config.cleanup_level).lower()
    ctx = context or AppContext()
    dic = dictionary or _dictionary

    if level == "off":
        text = re.sub(r" {2,}", " ", text)
        return text[0].upper() + text[1:]

    # 1. Remove hesitation fillers and parenthetical crutches
    text = _FILLER_RE.sub("", text)
    if level == "medium":
        text = _PAREN_FILLER_RE.sub(",", text)
        # Collapse stutters (run twice for triple stutters)
        text = _STUTTER_RE.sub(r"\1", text)
        text = _STUTTER_RE.sub(r"\1", text)
        # Resolve backtracking self-corrections
        text = _apply_backtracking(text)

    # 2. Spoken punctuation and newline commands
    text = _apply_spoken_commands(text)

    # 3. Clean punctuation spacing
    text = _clean_whitespace_and_punctuation(text)
    if not text:
        return ""

    # 4. Personal dictionary & voice snippets
    text = dic.apply(text)

    # 5. Smart capitalization & terminal command adaptation
    text = _fix_capitalization(text, ctx.category)

    return text.strip()


def _select_ai_provider() -> str:
    pref = config.ai_provider
    if pref == "none":
        return "none"
    if pref != "auto":
        return pref
    if config.groq_api_key:
        return "groq"
    if config.gemini_api_key:
        return "gemini"
    if config.openai_api_key:
        return "openai"
    if config.ollama_url:
        return "ollama"
    return "none"


def _build_ai_system_prompt(context: AppContext, vocab: list[str]) -> str:
    vocab_line = f"Preferred vocabulary spellings: {', '.join(vocab[:30])}.\n" if vocab else ""
    app_line = (
        f"Target application category: {context.category}"
        + (f" ({context.window_title[:60]})" if context.window_title else "")
        + ".\n"
    )
    return (
        "You are a silent voice-dictation post-processor (like Wispr Flow).\n"
        "Rewrite the dictated transcript so it reads as clean, natural typed text.\n"
        "Rules:\n"
        "- NEVER answer questions or reply conversationally to the transcript.\n"
        "- Remove filler words (um, uh, like, you know), stutters, and false starts.\n"
        "- Apply self-corrections (e.g. '2pm scratch that 3pm' -> '3pm').\n"
        "- Fix punctuation, capitalization, and format spoken lists cleanly.\n"
        "- Preserve the speaker's exact meaning, tone, and words.\n"
        "- For terminal/code contexts, preserve CLI flags, paths, and identifiers.\n"
        "- Output ONLY the final cleaned text with no quotes, markdown fences, or commentary.\n"
        + app_line
        + vocab_line
    )


def _ai_cleanup(
    text: str,
    context: AppContext,
    dictionary: PersonalDictionary,
    sys_prompt_override: str | None = None,
) -> str | None:
    provider = _select_ai_provider()
    if provider == "none" or not text.strip():
        return None

    vocab = dictionary.reload_if_changed().vocabulary
    sys_prompt = sys_prompt_override or _build_ai_system_prompt(context, vocab)
    timeout = config.ai_timeout_s

    try:
        if provider in ("groq", "openai"):
            if provider == "groq":
                if not config.groq_api_key:
                    return None
                url = "https://api.groq.com/openai/v1/chat/completions"
                api_key = config.groq_api_key
                model = config.groq_llm_model
            else:
                if not config.openai_api_key:
                    return None
                url = "https://api.openai.com/v1/chat/completions"
                api_key = config.openai_api_key
                model = config.openai_llm_model

            payload = {
                "model": model,
                "temperature": 0.0,
                "max_tokens": 512,
                "messages": [
                    {"role": "system", "content": sys_prompt},
                    {"role": "user", "content": text},
                ],
            }
            req = urllib.request.Request(
                url,
                data=json.dumps(payload).encode("utf-8"),
                headers={
                    "Content-Type": "application/json",
                    "Authorization": f"Bearer {api_key}",
                },
                method="POST",
            )
            with urllib.request.urlopen(req, timeout=timeout) as resp:
                data = json.loads(resp.read().decode("utf-8"))
            out = data["choices"][0]["message"]["content"].strip()
            return out or None

        if provider == "gemini":
            if not config.gemini_api_key:
                return None
            url = (
                f"https://generativelanguage.googleapis.com/v1beta/models/"
                f"{config.gemini_llm_model}:generateContent?key={config.gemini_api_key}"
            )
            payload = {
                "system_instruction": {"parts": [{"text": sys_prompt}]},
                "contents": [{"role": "user", "parts": [{"text": text}]}],
                "generationConfig": {"temperature": 0.0, "maxOutputTokens": 512},
            }
            req = urllib.request.Request(
                url,
                data=json.dumps(payload).encode("utf-8"),
                headers={"Content-Type": "application/json"},
                method="POST",
            )
            with urllib.request.urlopen(req, timeout=timeout) as resp:
                data = json.loads(resp.read().decode("utf-8"))
            candidates = data.get("candidates", [])
            if candidates:
                parts = candidates[0].get("content", {}).get("parts", [])
                out = "".join(p.get("text", "") for p in parts).strip()
                return out or None

        if provider == "ollama":
            base_url = (config.ollama_url or "http://localhost:11434").rstrip("/")
            url = f"{base_url}/api/chat"
            payload = {
                "model": config.ollama_model,
                "stream": False,
                "options": {"temperature": 0.0},
                "messages": [
                    {"role": "system", "content": sys_prompt},
                    {"role": "user", "content": text},
                ],
            }
            req = urllib.request.Request(
                url,
                data=json.dumps(payload).encode("utf-8"),
                headers={"Content-Type": "application/json"},
                method="POST",
            )
            with urllib.request.urlopen(req, timeout=timeout) as resp:
                data = json.loads(resp.read().decode("utf-8"))
            out = data.get("message", {}).get("content", "").strip()
            return out or None

    except (urllib.error.URLError, TimeoutError, KeyError, IndexError, ValueError):
        return None
    except Exception:
        return None

    return None


def process_with_mode(
    raw: str,
    context: AppContext | None = None,
    use_ai: bool = True,
) -> Tuple[str, str]:
    """
    Process raw Whisper output and return `(formatted_text, processing_mode)`
    where `processing_mode` is `'local'` or `'ai-cleaned'`.
    """
    ctx = context or AppContext()
    cleaned = deterministic_process(raw, context=ctx)
    if not cleaned:
        return "", "local"

    mode = "local"
    if use_ai and config.cleanup_level != "off":
        ai_out = _ai_cleanup(cleaned, ctx, _dictionary)
        if ai_out:
            cleaned = _dictionary.apply(ai_out.strip())
            mode = "ai-cleaned"

    if config.trailing_space and not cleaned.endswith(("\n", " ")):
        cleaned = cleaned + " "

    return cleaned, mode


def process(raw: str, context: AppContext | None = None) -> str:
    """Backwards-compatible entry point returning cleaned text string."""
    text, _ = process_with_mode(raw, context=context)
    return text


_PROMPT_INTRO_RE = re.compile(
    r"^(?:(?:hey|hi|okay|ok|so|please|can you|could you|would you|i want you to|i need you to|help me|write a prompt (?:to|for)|make a prompt (?:to|for))\s+)+",
    flags=re.IGNORECASE,
)


def convert_to_prompt_local(cleaned: str) -> str:
    """
    Convert rough spoken language into a clean, structured AI prompt locally
    with zero external API calls.
    """
    text = cleaned.strip()
    if not text:
        return ""

    stripped = _PROMPT_INTRO_RE.sub("", text).strip()
    if stripped:
        text = stripped[0].upper() + stripped[1:]

    # Split into sentences/clauses to separate main goal from constraints/details
    parts = [p.strip() for p in re.split(r"(?<=[.!?])\s+|\n+", text) if p.strip()]
    if len(parts) <= 1:
        # Short single-sentence request -> clean imperative prompt
        goal = text.rstrip(".")
        return f"Task: {goal}.\n\nProvide a clear, accurate, and concise response."

    goal = parts[0].rstrip(".")
    details = parts[1:]
    bullets = "\n".join(f"- {d.rstrip('.')}" for d in details)
    return f"Task: {goal}.\n\nRequirements:\n{bullets}\n\nOutput: Provide a clear, well-structured response."


def convert_to_prompt(
    raw: str,
    context: AppContext | None = None,
    use_ai: bool = True,
) -> Tuple[str, str]:
    """
    Clean raw speech and convert it into a structured AI prompt.
    Uses configured AI provider if available, otherwise falls back to local structuring.
    Returns `(prompt_text, processing_mode)` where mode is `'ai-prompt'` or `'local-prompt'`.
    """
    ctx = context or AppContext()
    cleaned = deterministic_process(raw, context=ctx)
    if not cleaned:
        return "", "local-prompt"

    if use_ai and config.ai_provider != "none":
        sys_prompt = (
            "You are an expert prompt engineer. Convert the user's rough spoken request "
            "into a clear, concise, well-structured AI prompt ready to paste into any LLM. "
            "Preserve all technical details and intent. Output ONLY the final prompt."
        )
        ai_out = _ai_cleanup(cleaned, ctx, _dictionary, sys_prompt_override=sys_prompt)
        if ai_out:
            return _dictionary.apply(ai_out.strip()), "ai-prompt"

    return convert_to_prompt_local(cleaned), "local-prompt"
