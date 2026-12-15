"""Professional ReportLab PDF report generator for AgentOS deliverables."""

import asyncio
import re
import textwrap
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple
from xml.sax.saxutils import escape

from pydantic import BaseModel, Field
from reportlab.lib import colors
from reportlab.lib.pagesizes import LETTER
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.lib.units import inch
from reportlab.platypus import (
    Image as RLImage,
    KeepTogether,
    PageBreak,
    Paragraph,
    Preformatted,
    SimpleDocTemplate,
    Spacer,
    Table,
    TableStyle,
)

from services.storage import get_output_root, resolve_safe_path


class PDFReportInput(BaseModel):
    task_id: str
    report_id: str = ""
    title: str
    objective: str
    category: str
    summary: str
    sections: List[Dict[str, str]] = Field(default_factory=list)
    recommendations: List[str] = Field(default_factory=list)
    sources: List[Dict[str, Any]] = Field(default_factory=list)
    analysis_data: Optional[Dict[str, Any]] = None
    charts: List[Dict[str, Any]] = Field(default_factory=list)
    verification_status: str = "Verified"
    verification_notes: List[str] = Field(default_factory=list)
    model_name: str = ""
    include_cover_page: bool = True


class PDFReportOutput(BaseModel):
    ok: bool
    report_id: str = ""
    file_name: str = ""
    size_bytes: int = 0
    error: Optional[str] = None


BRAND_NAVY = colors.HexColor("#0F172A")
BRAND_PURPLE = colors.HexColor("#6D28D9")
BRAND_BLUE = colors.HexColor("#0284C7")
SURFACE_LIGHT = colors.HexColor("#F8FAFC")
ROW_ALT = colors.HexColor("#F1F5F9")
BORDER_GRAY = colors.HexColor("#CBD5E1")
CODE_BG = colors.HexColor("#F1F5F9")
CODE_BORDER = colors.HexColor("#64748B")
TEXT_DARK = colors.HexColor("#0F172A")
TEXT_CODE = colors.HexColor("#000000")
TEXT_MUTED = colors.HexColor("#475569")


def _safe_p(text: Any) -> str:
    return escape(str(text or "")).replace("\n", "<br/>")


_KNOWN_LANG_ALIASES = {
    "java",
    "python",
    "py",
    "c",
    "cpp",
    "c++",
    "cc",
    "cxx",
    "cs",
    "csharp",
    "c#",
    "javascript",
    "js",
    "jsx",
    "typescript",
    "ts",
    "tsx",
    "sql",
    "mysql",
    "postgres",
    "postgresql",
    "bash",
    "sh",
    "shell",
    "powershell",
    "ps1",
    "go",
    "golang",
    "rust",
    "rs",
    "kotlin",
    "kt",
    "swift",
    "ruby",
    "rb",
    "php",
    "r",
    "scala",
    "dart",
    "json",
    "yaml",
    "yml",
    "xml",
    "html",
    "css",
    "markdown",
    "md",
    "text",
    "plaintext",
    "txt",
}

_INLINE_FENCE_PAIR_RE = re.compile(r"```[ \t]*([a-zA-Z0-9_+#.-]{0,16})[ \t]*([\s\S]*?)```")
_INLINE_CODE_SPLIT_RE = re.compile(r"(`[^`\n]+`)")
_BOLD_RE = re.compile(r"\*\*([^*\n]+)\*\*")

_CODE_UNICODE_TRANS = str.maketrans(
    {
        "\u2192": "->",
        "\u2190": "<-",
        "\u2194": "<->",
        "\u21d2": "=>",
        "\u2014": "--",
        "\u2013": "-",
        "\u2018": "'",
        "\u2019": "'",
        "\u201c": '"',
        "\u201d": '"',
        "\u00a0": " ",
        "\u200b": "",
    }
)


def _inline_rich_p(text: Any) -> str:
    """Safely render inline Markdown (`code` and **bold**) into XML-escaped ReportLab markup."""
    parts = _INLINE_CODE_SPLIT_RE.split(str(text or ""))
    rendered: List[str] = []
    for part in parts:
        if not part:
            continue
        if len(part) >= 2 and part.startswith("`") and part.endswith("`"):
            inner = escape(part[1:-1])
            rendered.append(f"<font name='Courier-Bold' size='9' color='#1E1B4B'>{inner}</font>")
        else:
            escaped = escape(part)
            escaped = _BOLD_RE.sub(r"<b>\1</b>", escaped)
            rendered.append(escaped)
    return "".join(rendered)


def _normalize_code_text(raw_code: str) -> str:
    cleaned = str(raw_code or "").replace("\r\n", "\n").replace("\r", "\n")
    if "\n" not in cleaned and "\\n" in cleaned:
        cleaned = cleaned.replace("\\n", "\n")
    cleaned = cleaned.expandtabs(4).translate(_CODE_UNICODE_TRANS)
    lines = cleaned.splitlines()
    while lines and not lines[0].strip():
        lines.pop(0)
    while lines and not lines[-1].strip():
        lines.pop()
    if not lines:
        return ""
    return textwrap.dedent("\n".join(lines))


_BRACE_LANGS = {
    "java", "c", "cpp", "c++", "cc", "cxx", "cs", "csharp", "c#",
    "javascript", "js", "jsx", "typescript", "ts", "tsx",
    "go", "golang", "rust", "rs", "kotlin", "kt", "swift", "php", "scala", "dart", "css",
}


def _should_keep_inline_braces(text: str, open_idx: int) -> bool:
    """Return True if `{ ... }` is a short single-expression/array initializer without `;` or nested `{`."""
    n = len(text)
    i = open_idx + 1
    in_sq = in_dq = in_bt = False
    esc = False
    while i < n:
        ch = text[i]
        if esc:
            esc = False
            i += 1
            continue
        if (in_sq or in_dq or in_bt) and ch == "\\":
            esc = True
            i += 1
            continue
        if in_sq:
            if ch == "'":
                in_sq = False
        elif in_dq:
            if ch == '"':
                in_dq = False
        elif in_bt:
            if ch == "`":
                in_bt = False
        else:
            if ch == "'":
                in_sq = True
            elif ch == '"':
                in_dq = True
            elif ch == "`":
                in_bt = True
            elif ch in ";{\n":
                return False
            elif ch == "}":
                return (i - open_idx) <= 52
        i += 1
    return False


def _format_brace_code(text: str) -> str:
    """Deterministically unflatten brace-delimited code while preserving string literals, comments, and `for(...)`."""
    out: List[str] = []
    indent = 0
    paren_depth = 0
    in_sq = in_dq = in_bt = in_line_comment = in_block_comment = False
    esc = False
    inline_brace_depth = 0
    at_line_start = True
    n = len(text)
    i = 0

    def _emit_indent() -> None:
        nonlocal at_line_start
        if at_line_start and indent > 0:
            out.append("    " * indent)
        at_line_start = False

    def _newline() -> None:
        nonlocal at_line_start
        while out and out[-1] in (" ", "\t"):
            out.pop()
        if out and not out[-1].endswith("\n"):
            out.append("\n")
        at_line_start = True

    while i < n:
        ch = text[i]
        nxt = text[i + 1] if i + 1 < n else ""

        if in_line_comment:
            _emit_indent()
            out.append(ch)
            if ch == "\n":
                in_line_comment = False
                at_line_start = True
            i += 1
            continue

        if in_block_comment:
            _emit_indent()
            out.append(ch)
            if ch == "*" and nxt == "/":
                out.append("/")
                in_block_comment = False
                i += 2
                continue
            if ch == "\n":
                at_line_start = True
            i += 1
            continue

        if in_sq or in_dq or in_bt:
            _emit_indent()
            out.append(ch)
            if esc:
                esc = False
            elif ch == "\\":
                esc = True
            elif (in_sq and ch == "'") or (in_dq and ch == '"') or (in_bt and ch == "`"):
                in_sq = in_dq = in_bt = False
            i += 1
            continue

        if ch == "/" and nxt == "/":
            _emit_indent()
            out.append("//")
            in_line_comment = True
            i += 2
            continue
        if ch == "/" and nxt == "*":
            _emit_indent()
            out.append("/*")
            in_block_comment = True
            i += 2
            continue
        if ch == "'":
            _emit_indent()
            out.append(ch)
            in_sq = True
            i += 1
            continue
        if ch == '"':
            _emit_indent()
            out.append(ch)
            in_dq = True
            i += 1
            continue
        if ch == "`":
            _emit_indent()
            out.append(ch)
            in_bt = True
            i += 1
            continue

        if ch in ("\n", "\r"):
            if not at_line_start:
                _newline()
            i += 1
            continue

        if ch in (" ", "\t"):
            if not at_line_start and out and out[-1] not in (" ", "\t", "\n"):
                out.append(" ")
            i += 1
            continue

        if ch == "(":
            paren_depth += 1
            _emit_indent()
            out.append(ch)
            i += 1
            continue
        if ch == ")":
            paren_depth = max(0, paren_depth - 1)
            _emit_indent()
            out.append(ch)
            i += 1
            continue

        if ch == "{":
            if inline_brace_depth > 0 or _should_keep_inline_braces(text, i):
                inline_brace_depth += 1
                _emit_indent()
                if out and out[-1] not in (" ", "\n", "(", "["):
                    out.append(" ")
                out.append("{ ")
                i += 1
                continue
            _emit_indent()
            if out and out[-1] not in (" ", "\n", "(", "["):
                out.append(" ")
            out.append("{")
            indent += 1
            _newline()
            i += 1
            continue

        if ch == "}":
            if inline_brace_depth > 0:
                inline_brace_depth -= 1
                _emit_indent()
                if out and out[-1] not in (" ", "\n"):
                    out.append(" ")
                out.append("}")
                i += 1
                continue
            if not at_line_start:
                _newline()
            indent = max(0, indent - 1)
            _emit_indent()
            out.append("}")
            # Keep `;` attached for struct/class endings like `};`
            rest_peek = text[i + 1 :].lstrip(" \t")
            if rest_peek.startswith(";"):
                semi_offset = text.find(";", i + 1)
                out.append(";")
                i = semi_offset + 1
                _newline()
            elif re.match(r"^(?:else|catch|finally)\b", rest_peek):
                out.append(" ")
                i += 1
            else:
                _newline()
                i += 1
            continue

        if ch == ";" and paren_depth == 0:
            _emit_indent()
            out.append(";")
            # Preserve trailing inline `//` comment on the same line if present
            after = text[i + 1 :]
            if after.lstrip(" \t").startswith("//"):
                out.append(" ")
            else:
                _newline()
            i += 1
            continue

        _emit_indent()
        out.append(ch)
        i += 1

    return "\n".join(line.rstrip() for line in "".join(out).splitlines() if line.strip() or indent == 0).strip()


def _format_sql_code(text: str) -> str:
    """Split flattened single-line SQL onto readable clause-aligned lines outside quotes."""
    clause_re = re.compile(
        r"\s+(?=(?:FROM|WHERE|GROUP\s+BY|HAVING|ORDER\s+BY|LIMIT|INNER\s+JOIN|LEFT\s+JOIN|RIGHT\s+JOIN|JOIN|VALUES|SET)\b)",
        re.IGNORECASE,
    )
    parts = re.split(r"('(?:[^'\\]|\\.)*'|\"(?:[^\"\\]|\\.)*\")", text)
    rebuilt: List[str] = []
    for idx, part in enumerate(parts):
        if idx % 2 == 1:
            rebuilt.append(part)
        else:
            updated = clause_re.sub("\n    ", part)
            updated = re.sub(r";\s*(?=\S)", ";\n", updated)
            rebuilt.append(updated)
    return "".join(rebuilt).strip()


def _format_python_code(text: str) -> str:
    """Split flattened Python on top-level `;` while preserving indentation, suites, comments, and strings."""
    result_lines: List[str] = []
    in_tq: Optional[str] = None
    in_sq = in_dq = False
    esc = False
    paren = 0

    for raw_ln in text.splitlines():
        if in_tq is not None:
            result_lines.append(raw_ln.rstrip())
            # Track closing triple quote across lines
            idx = 0
            while idx < len(raw_ln):
                if esc:
                    esc = False
                    idx += 1
                    continue
                if raw_ln[idx] == "\\":
                    esc = True
                    idx += 1
                    continue
                if raw_ln[idx : idx + 3] == in_tq:
                    in_tq = None
                    idx += 3
                    break
                idx += 1
            continue

        line_indent = raw_ln[: len(raw_ln) - len(raw_ln.lstrip(" \t"))]
        body_indent = line_indent
        buf: List[str] = []
        in_comment = False
        has_split = False
        i = len(line_indent)
        n = len(raw_ln)

        while i < n:
            ch = raw_ln[i]
            if in_comment:
                buf.append(ch)
                i += 1
                continue
            if in_tq is not None:
                buf.append(ch)
                if esc:
                    esc = False
                elif ch == "\\":
                    esc = True
                elif raw_ln[i : i + 3] == in_tq:
                    buf.append(in_tq[1:])
                    in_tq = None
                    i += 3
                    continue
                i += 1
                continue
            if in_sq or in_dq:
                buf.append(ch)
                if esc:
                    esc = False
                elif ch == "\\":
                    esc = True
                elif (in_sq and ch == "'") or (in_dq and ch == '"'):
                    in_sq = in_dq = False
                i += 1
                continue

            if raw_ln[i : i + 3] in ("'''", '"""'):
                in_tq = raw_ln[i : i + 3]
                buf.append(in_tq)
                i += 3
                continue
            if ch == "'":
                in_sq = True
                buf.append(ch)
                i += 1
                continue
            if ch == '"':
                in_dq = True
                buf.append(ch)
                i += 1
                continue
            if ch == "#":
                in_comment = True
                buf.append(ch)
                i += 1
                continue
            if ch in "([{":
                paren += 1
                buf.append(ch)
                i += 1
                continue
            if ch in ")]}":
                paren = max(0, paren - 1)
                buf.append(ch)
                i += 1
                continue

            # Handle inline compound suite header like `def f(): x = 1; return x`
            if ch == ":" and paren == 0:
                rest_after_colon = raw_ln[i + 1 :].strip()
                prefix_txt = "".join(buf).lstrip()
                is_suite_kw = bool(
                    re.match(r"^(?:def|async\s+def|class|if|elif|else|for|async\s+for|while|try|except|finally|with|async\s+with)\b", prefix_txt)
                )
                if is_suite_kw and rest_after_colon and not rest_after_colon.startswith("#"):
                    buf.append(":")
                    result_lines.append(f"{line_indent}{''.join(buf).strip()}")
                    buf.clear()
                    body_indent = f"{line_indent}    "
                    has_split = True
                    i += 1
                    while i < n and raw_ln[i] in (" ", "\t"):
                        i += 1
                    continue

            if ch == ";" and paren == 0:
                stmt = "".join(buf).strip()
                if stmt:
                    prefix = body_indent if has_split else line_indent
                    result_lines.append(f"{prefix}{stmt}")
                buf.clear()
                has_split = True
                i += 1
                while i < n and raw_ln[i] in (" ", "\t"):
                    i += 1
                continue

            buf.append(ch)
            i += 1

        tail = "".join(buf).strip() if has_split else "".join(buf).rstrip()
        if tail or not has_split:
            prefix = body_indent if has_split else line_indent
            result_lines.append(f"{prefix}{tail}".rstrip())

    return "\n".join(result_lines).strip()


def _reformat_flattened_code(dedented: str, lang: str) -> str:
    """Expand flattened single/double-line LLM code outputs while leaving normal multi-line code untouched."""
    lines = dedented.splitlines()
    low_lang = (lang or "").strip().lower()
    is_brace = low_lang in _BRACE_LANGS or (not low_lang and "{" in dedented and "}" in dedented and ";" in dedented)
    is_sql = low_lang in {"sql", "mysql", "postgres", "postgresql"}
    is_python = low_lang in {"py", "python"}

    is_flattened_brace = is_brace and (
        (len(lines) == 1 and (dedented.count(";") >= 2 or ("{" in dedented and "}" in dedented and len(dedented) >= 48)))
        or (len(lines) <= 3 and any(len(ln) >= 90 and ln.count(";") >= 2 for ln in lines))
    )
    if is_flattened_brace:
        formatted = _format_brace_code(dedented)
        return formatted or dedented

    if is_sql and len(lines) == 1 and len(dedented) > 65:
        return _format_sql_code(dedented)

    if is_python and len(lines) <= 2 and ";" in dedented:
        return _format_python_code(dedented)

    return dedented


def _wrap_code_lines(raw_code: str, lang: str = "", width: int = 76) -> List[str]:
    """Preserve indentation and line breaks while unflattening collapsed lines and wrapping safely."""
    dedented = _normalize_code_text(raw_code)
    if not dedented:
        return [""]
    dedented = _reformat_flattened_code(dedented, lang)
    wrapped: List[str] = []
    for line in dedented.splitlines():
        if len(line) <= width:
            wrapped.append(line)
        else:
            indent_len = len(line) - len(line.lstrip(" "))
            sub_indent = " " * min(indent_len + 4, 16)
            chunks = textwrap.wrap(
                line,
                width=width,
                subsequent_indent=sub_indent,
                replace_whitespace=False,
                drop_whitespace=False,
                break_long_words=True,
                break_on_hyphens=False,
            )
            wrapped.extend(chunk.rstrip() for chunk in chunks if chunk != "")
    return wrapped or [""]


def _extract_lang_and_inline_head(after_ticks: str) -> Tuple[str, str]:
    """Separate optional fence language token from any inline code on the opening fence line."""
    stripped = after_ticks.lstrip(" \t")
    if not stripped:
        return "", ""
    m = re.match(r"^([a-zA-Z0-9_+#.-]{1,16})(?:[ \t]+(.*))?$", stripped)
    if not m:
        return "", stripped
    candidate = m.group(1)
    rest = (m.group(2) or "").rstrip()
    if candidate.lower() in _KNOWN_LANG_ALIASES or (not rest and candidate.isalpha() and len(candidate) <= 12):
        return candidate, rest
    return "", stripped


def _parse_markdown_blocks(raw_content: str) -> List[Tuple[str, str, str]]:
    """Stateful Markdown parser returning ordered tuples of ('prose'|'code', lang, text).

    Handles standard fenced code blocks, spaced fences (``` java), inline single-line
    fences (```java ... ```), inline prose+fence starts, and unclosed trailing fences
    without mis-pairing closing backticks as opening fences.
    """
    text = str(raw_content or "").replace("\r\n", "\n").replace("\r", "\n")
    if "\n" not in text and "\\n" in text:
        text = text.replace("\\n", "\n")

    blocks: List[Tuple[str, str, str]] = []
    prose_lines: List[str] = []
    code_lines: List[str] = []
    in_code = False
    code_lang = ""

    def _flush_prose() -> None:
        if prose_lines:
            joined = "\n".join(prose_lines).strip()
            if joined:
                blocks.append(("prose", "", joined))
            prose_lines.clear()

    def _flush_code() -> None:
        code_body = "\n".join(code_lines)
        blocks.append(("code", code_lang, code_body))
        code_lines.clear()

    for line in text.splitlines():
        if not in_code:
            if "```" not in line:
                prose_lines.append(line)
                continue

            # Process one or more fences appearing on this single line
            cursor = 0
            line_len = len(line)
            while cursor < line_len:
                open_idx = line.find("```", cursor)
                if open_idx == -1:
                    tail = line[cursor:]
                    if tail.strip():
                        prose_lines.append(tail)
                    break

                prefix = line[cursor:open_idx]
                if prefix.strip():
                    prose_lines.append(prefix.rstrip())

                after_open = line[open_idx + 3 :]
                close_rel = after_open.find("```")
                if close_rel != -1:
                    # Complete inline fenced block on a single line
                    _flush_prose()
                    inside = after_open[:close_rel]
                    lang, first_code = _extract_lang_and_inline_head(inside)
                    blocks.append(("code", lang, first_code or inside.strip()))
                    cursor = open_idx + 3 + close_rel + 3
                    continue

                # Opening multi-line fenced code block
                _flush_prose()
                code_lang, first_code = _extract_lang_and_inline_head(after_open)
                in_code = True
                if first_code:
                    code_lines.append(first_code)
                break
        else:
            stripped = line.strip()
            if stripped == "```":
                _flush_code()
                in_code = False
                code_lang = ""
            elif stripped.endswith("```") and not stripped.startswith("```"):
                # Closing fence placed at the end of the last code line
                idx = line.rfind("```")
                before_close = line[:idx].rstrip()
                if before_close:
                    code_lines.append(before_close)
                _flush_code()
                in_code = False
                code_lang = ""
            elif stripped.startswith("```") and len(stripped) <= 20:
                _flush_code()
                in_code = False
                code_lang = ""
            else:
                code_lines.append(line)

    if in_code:
        _flush_code()
    _flush_prose()
    return blocks


def _format_lang_badge(lang: str) -> str:
    low = (lang or "").strip().lower()
    mapping = {
        "py": "PYTHON",
        "python": "PYTHON",
        "java": "JAVA",
        "js": "JAVASCRIPT",
        "javascript": "JAVASCRIPT",
        "ts": "TYPESCRIPT",
        "typescript": "TYPESCRIPT",
        "cpp": "C++",
        "c++": "C++",
        "c": "C",
        "cs": "C#",
        "csharp": "C#",
        "c#": "C#",
        "sql": "SQL",
        "mysql": "SQL",
        "postgres": "POSTGRESQL",
        "postgresql": "POSTGRESQL",
        "bash": "BASH",
        "sh": "SHELL",
        "go": "GO",
        "rust": "RUST",
    }
    label = mapping.get(low, low.upper() if low else "")
    return f"{label} CODE" if label else "CODE EXAMPLE"


CONTENT_WIDTH = 7.3 * inch


def _render_code_card(
    code_text: str,
    lang: str,
    *,
    code_style: ParagraphStyle,
    hdr_style: ParagraphStyle,
) -> List[Any]:
    """Render a fenced code block inside a high-contrast monospace card with smooth page breaks."""
    lines = _wrap_code_lines(code_text, lang=lang, width=80)
    label = _format_lang_badge(lang)
    rows: List[List[Any]] = [[Paragraph(f"<b>{escape(label)}</b>", hdr_style)]]

    if len(lines) <= 14:
        rows.append([Preformatted("\n".join(lines), code_style)])
        style_cmds: List[Any] = [
            ("BACKGROUND", (0, 0), (-1, 0), BRAND_NAVY),
            ("BACKGROUND", (0, 1), (-1, -1), CODE_BG),
            ("BOX", (0, 0), (-1, -1), 0.9, CODE_BORDER),
            ("LINEBEFORE", (0, 1), (0, -1), 3.5, BRAND_PURPLE),
            ("LEFTPADDING", (0, 0), (-1, -1), 12),
            ("RIGHTPADDING", (0, 0), (-1, -1), 12),
            ("TOPPADDING", (0, 0), (-1, 0), 5),
            ("BOTTOMPADDING", (0, 0), (-1, 0), 5),
            ("TOPPADDING", (0, 1), (-1, 1), 7),
            ("BOTTOMPADDING", (0, 1), (-1, 1), 7),
            ("VALIGN", (0, 0), (-1, -1), "TOP"),
            ("NOSPLIT", (0, 0), (-1, -1)),
        ]
        tbl = Table(rows, colWidths=[CONTENT_WIDTH], repeatRows=1)
        tbl.setStyle(TableStyle(style_cmds))
        return [Spacer(1, 3), tbl, Spacer(1, 6)]

    # Split long code blocks into 6-line chunks so pages pack efficiently without giant blank gaps
    chunk_size = 6
    for idx in range(0, len(lines), chunk_size):
        chunk_text = "\n".join(lines[idx : idx + chunk_size])
        rows.append([Preformatted(chunk_text, code_style)])

    style_cmds = [
        ("BACKGROUND", (0, 0), (-1, 0), BRAND_NAVY),
        ("BACKGROUND", (0, 1), (-1, -1), CODE_BG),
        ("BOX", (0, 0), (-1, -1), 0.9, CODE_BORDER),
        ("LINEBEFORE", (0, 1), (0, -1), 3.5, BRAND_PURPLE),
        ("LEFTPADDING", (0, 0), (-1, -1), 12),
        ("RIGHTPADDING", (0, 0), (-1, -1), 12),
        ("TOPPADDING", (0, 0), (-1, 0), 5),
        ("BOTTOMPADDING", (0, 0), (-1, 0), 5),
        ("TOPPADDING", (0, 1), (-1, 1), 7),
        ("BOTTOMPADDING", (0, 1), (-1, -2), 0),
        ("TOPPADDING", (0, 2), (-1, -1), 0),
        ("BOTTOMPADDING", (0, -1), (-1, -1), 7),
        ("VALIGN", (0, 0), (-1, -1), "TOP"),
        # Keep the language header glued to at least the first chunk of code
        ("NOSPLIT", (0, 0), (-1, 1)),
    ]
    tbl = Table(rows, colWidths=[CONTENT_WIDTH], repeatRows=1)
    tbl.setStyle(TableStyle(style_cmds))
    return [Spacer(1, 3), tbl, Spacer(1, 6)]


def _preprocess_prose_chunk(chunk: str) -> str:
    """Split inline Markdown headings (`###`) and merged list bullets onto separate lines safely."""
    parts = _INLINE_CODE_SPLIT_RE.split(chunk)
    rebuilt: List[str] = []
    for part in parts:
        if not part:
            continue
        if len(part) >= 2 and part.startswith("`") and part.endswith("`"):
            rebuilt.append(part)
            continue
        # Move inline Markdown headings (`##` through `######`) onto their own lines (safe for `C#` / `#1`)
        seg = re.sub(r"(?<=\S)\s+(?=#{2,6}\s+\S)", "\n", part)
        # Split inline bullets merged after punctuation (`:`, `.`, `!`, `?`, `;`) or bold/code/bullet-dot markers
        seg = re.sub(r"(?<=[:.!?;])\s+(?=[-*•]\s+\S)", "\n", seg)
        seg = re.sub(r"(?<=\S)\s+(?=•\s+\S)", "\n", seg)
        seg = re.sub(r"(?<=\S)\s+(?=[-*]\s+(?:\*\*[^*\n]+\*\*|`[^`\n]+`))", "\n", seg)
        # Split inline sequential numbered items after sentence punctuation
        seg = re.sub(r"(?<=[:.!?;])\s+(?=\d{1,2}[.)]\s+[A-Za-z`*])", "\n", seg)
        rebuilt.append(seg)
    return "".join(rebuilt)


def _render_section_flowables(
    content: str,
    *,
    body_style: ParagraphStyle,
    h2_style: ParagraphStyle,
    bullet_style: ParagraphStyle,
    caption_style: ParagraphStyle,
    code_style: ParagraphStyle,
    code_hdr_style: ParagraphStyle,
) -> List[Any]:
    """Parse prose, subheadings, lists, captions, and fenced code blocks into ReportLab flowables."""
    flowables: List[Any] = []

    def _emit_prose(chunk: str, *, followed_by_code: bool = False) -> None:
        items: List[Tuple[str, str]] = []
        buf: List[str] = []

        def _flush_buf() -> None:
            if buf:
                items.append(("para", " ".join(buf)))
                buf.clear()

        normalized_chunk = _preprocess_prose_chunk(chunk)
        for raw_line in normalized_chunk.splitlines():
            line = raw_line.strip()
            if not line:
                _flush_buf()
                continue
            hdr_match = re.match(r"^#{1,6}\s*(.+?)\s*#*$", line)
            if hdr_match and not line.startswith("#include"):
                _flush_buf()
                items.append(("h2", hdr_match.group(1)))
                continue
            if line.startswith(("- ", "* ", "• ")):
                _flush_buf()
                items.append(("bullet", line[2:].strip()))
                continue
            num_match = re.match(r"^(\d+)[.)]\s+(.*)$", line)
            if num_match:
                _flush_buf()
                items.append(("num", f"{num_match.group(1)}::{num_match.group(2).strip()}"))
                continue
            buf.append(line)
        _flush_buf()

        last_idx = len(items) - 1
        for idx, (kind, payload) in enumerate(items):
            is_last_before_code = followed_by_code and idx == last_idx
            if kind == "h2":
                flowables.append(Paragraph(_inline_rich_p(payload), h2_style))
            elif kind == "bullet":
                style_to_use = (
                    ParagraphStyle("AgentOSBulletKeep", parent=bullet_style, keepWithNext=True)
                    if is_last_before_code
                    else bullet_style
                )
                flowables.append(Paragraph(f"&bull;&nbsp; {_inline_rich_p(payload)}", style_to_use))
            elif kind == "num":
                num_str, rest_str = payload.split("::", 1)
                style_to_use = (
                    ParagraphStyle("AgentOSNumKeep", parent=bullet_style, keepWithNext=True)
                    if is_last_before_code
                    else bullet_style
                )
                flowables.append(Paragraph(f"<b>{num_str}.</b> {_inline_rich_p(rest_str)}", style_to_use))
            else:
                # Attach short intro/caption lines tightly to the following code block so captions never orphan
                is_bold_caption = bool(re.match(r"^\*\*[^*]+\*\*$", payload.strip()))
                is_short_intro = len(payload) <= 130 and (payload.rstrip().endswith(":") or is_bold_caption)
                if is_last_before_code and is_short_intro:
                    flowables.append(Paragraph(_inline_rich_p(payload), caption_style))
                elif is_last_before_code:
                    flowables.append(
                        Paragraph(
                            _inline_rich_p(payload),
                            ParagraphStyle("AgentOSBodyKeep", parent=body_style, keepWithNext=True),
                        )
                    )
                else:
                    flowables.append(Paragraph(_inline_rich_p(payload), body_style))

    parsed_blocks = _parse_markdown_blocks(content)
    for idx, (block_kind, lang, body) in enumerate(parsed_blocks):
        if block_kind == "code":
            flowables.extend(
                _render_code_card(
                    body,
                    lang,
                    code_style=code_style,
                    hdr_style=code_hdr_style,
                )
            )
        else:
            next_is_code = (idx + 1 < len(parsed_blocks)) and (parsed_blocks[idx + 1][0] == "code")
            _emit_prose(body, followed_by_code=next_is_code)

    return flowables or [Paragraph(_safe_p(content), body_style)]


def _build_pdf_sync(input_data: PDFReportInput) -> PDFReportOutput:
    report_id = (input_data.report_id or "").strip() or f"rpt_{uuid.uuid4().hex[:12]}"
    file_name = f"{report_id}.pdf"
    target_path = resolve_safe_path(get_output_root(), file_name)
    charts_dir = (get_output_root() / "charts").resolve()

    styles = getSampleStyleSheet()
    title_style = ParagraphStyle(
        "AgentOSTitle",
        parent=styles["Title"],
        fontName="Helvetica-Bold",
        fontSize=21,
        leading=26,
        textColor=BRAND_NAVY,
        spaceAfter=6,
    )
    h1_style = ParagraphStyle(
        "AgentOSH1",
        parent=styles["Heading1"],
        fontName="Helvetica-Bold",
        fontSize=13.5,
        leading=17.5,
        textColor=BRAND_PURPLE,
        spaceBefore=9,
        spaceAfter=4,
        keepWithNext=True,
    )
    body_style = ParagraphStyle(
        "AgentOSBody",
        parent=styles["BodyText"],
        fontName="Helvetica",
        fontSize=10,
        leading=14.2,
        textColor=TEXT_DARK,
        spaceAfter=4.5,
    )
    h2_style = ParagraphStyle(
        "AgentOSH2",
        parent=styles["Heading2"],
        fontName="Helvetica-Bold",
        fontSize=11.5,
        leading=15,
        textColor=BRAND_NAVY,
        spaceBefore=6,
        spaceAfter=3,
        keepWithNext=True,
    )
    caption_style = ParagraphStyle(
        "AgentOSCaption",
        parent=body_style,
        fontName="Helvetica-Bold",
        fontSize=9.8,
        leading=13.5,
        textColor=BRAND_NAVY,
        spaceBefore=5,
        spaceAfter=2,
        keepWithNext=True,
    )
    bullet_style = ParagraphStyle(
        "AgentOSBullet",
        parent=body_style,
        leftIndent=14,
        spaceAfter=3,
    )
    code_style = ParagraphStyle(
        "AgentOSCode",
        parent=styles["Code"],
        fontName="Courier",
        fontSize=9.5,
        leading=13.8,
        textColor=TEXT_CODE,
        leftIndent=0,
        rightIndent=0,
    )
    small_style = ParagraphStyle(
        "AgentOSSmall",
        parent=styles["BodyText"],
        fontName="Helvetica",
        fontSize=8.5,
        leading=11.5,
        textColor=TEXT_MUTED,
        spaceAfter=2,
    )
    cell_style = ParagraphStyle(
        "AgentOSCell",
        parent=styles["BodyText"],
        fontName="Helvetica",
        fontSize=8.5,
        leading=11,
        textColor=TEXT_DARK,
    )
    cell_hdr_style = ParagraphStyle(
        "AgentOSCellHdr",
        parent=styles["BodyText"],
        fontName="Helvetica-Bold",
        fontSize=8.5,
        leading=11,
        textColor=colors.white,
    )

    generated_str = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC")

    def _draw_chrome(canvas: Any, doc: Any) -> None:
        canvas.saveState()
        # Top accent line
        canvas.setStrokeColor(BRAND_PURPLE)
        canvas.setLineWidth(2)
        canvas.line(0.60 * inch, LETTER[1] - 0.52 * inch, LETTER[0] - 0.60 * inch, LETTER[1] - 0.52 * inch)
        canvas.setFont("Helvetica-Bold", 8.5)
        canvas.setFillColor(BRAND_PURPLE)
        canvas.drawString(0.60 * inch, LETTER[1] - 0.45 * inch, "AgentOS · Autonomous Multi-Agent Report")
        canvas.setFont("Helvetica", 8)
        canvas.setFillColor(TEXT_MUTED)
        canvas.drawRightString(LETTER[0] - 0.60 * inch, LETTER[1] - 0.45 * inch, f"Task {input_data.task_id}")

        # Footer with page number
        canvas.setStrokeColor(BORDER_GRAY)
        canvas.setLineWidth(0.75)
        canvas.line(0.60 * inch, 0.52 * inch, LETTER[0] - 0.60 * inch, 0.52 * inch)
        canvas.drawString(0.60 * inch, 0.37 * inch, f"Generated {generated_str} · Status: {input_data.verification_status}")
        canvas.drawRightString(LETTER[0] - 0.60 * inch, 0.37 * inch, f"Page {doc.page}")
        canvas.restoreState()

    story: List[Any] = []

    # Title Page / Header Block
    if input_data.include_cover_page:
        banner_tbl = Table(
            [[Paragraph("<font color='#FFFFFF'><b>AgentOS INTELLIGENCE DELIVERABLE</b></font>", body_style)]],
            colWidths=[CONTENT_WIDTH],
        )
        banner_tbl.setStyle(
            TableStyle(
                [
                    ("BACKGROUND", (0, 0), (-1, -1), BRAND_PURPLE),
                    ("LEFTPADDING", (0, 0), (-1, -1), 12),
                    ("TOPPADDING", (0, 0), (-1, -1), 8),
                    ("BOTTOMPADDING", (0, 0), (-1, -1), 8),
                ]
            )
        )
        story.append(banner_tbl)
        story.append(Spacer(1, 10))

    story.append(Paragraph(_safe_p(input_data.title), title_style))
    story.append(
        Paragraph(
            f"<b>Category:</b> {_safe_p(input_data.category)} &nbsp;|&nbsp; "
            f"<b>Date:</b> {generated_str} &nbsp;|&nbsp; "
            f"<b>Verification:</b> {_safe_p(input_data.verification_status)}",
            small_style,
        )
    )
    if input_data.model_name:
        story.append(Paragraph(f"<b>Engine:</b> {_safe_p(input_data.model_name)} + LangGraph", small_style))
    story.append(Spacer(1, 6))

    meta_tbl = Table(
        [
            [Paragraph("<b>Task Objective</b>", cell_hdr_style)],
            [Paragraph(_safe_p(input_data.objective), cell_style)],
        ],
        colWidths=[CONTENT_WIDTH],
    )
    meta_tbl.setStyle(
        TableStyle(
            [
                ("BACKGROUND", (0, 0), (-1, 0), BRAND_NAVY),
                ("BACKGROUND", (0, 1), (-1, 1), SURFACE_LIGHT),
                ("BOX", (0, 0), (-1, -1), 0.75, BORDER_GRAY),
                ("PADDING", (0, 0), (-1, -1), 7),
            ]
        )
    )
    story.append(meta_tbl)
    story.append(Spacer(1, 8))

    # Executive Summary
    story.append(Paragraph("Executive Summary", h1_style))
    story.append(Paragraph(_inline_rich_p(input_data.summary), body_style))

    # Structured Narrative Sections (with subheadings, lists, captions, and fenced code cards)
    for sec in input_data.sections:
        heading = sec.get("heading") or "Findings"
        content = sec.get("content") or ""
        story.append(Paragraph(_safe_p(heading), h1_style))
        story.extend(
            _render_section_flowables(
                content,
                body_style=body_style,
                h2_style=h2_style,
                bullet_style=bullet_style,
                caption_style=caption_style,
                code_style=code_style,
                code_hdr_style=cell_hdr_style,
            )
        )

    # Deterministic Dataset Analysis Tables
    analysis = input_data.analysis_data or {}
    if analysis.get("ok"):
        story.append(Paragraph("Quantitative Dataset Summary (Pandas)", h1_style))
        bm = analysis.get("business_metrics") or {}
        summary_rows = [
            [Paragraph("<b>Metric</b>", cell_hdr_style), Paragraph("<b>Value</b>", cell_hdr_style)],
            [Paragraph("Total Rows", cell_style), Paragraph(f"{analysis.get('row_count', 0):,}", cell_style)],
            [Paragraph("Total Columns", cell_style), Paragraph(f"{analysis.get('column_count', 0)}", cell_style)],
            [Paragraph("Duplicate Rows", cell_style), Paragraph(f"{analysis.get('duplicate_rows', 0):,}", cell_style)],
        ]
        if bm.get("primary_metric"):
            summary_rows.append(
                [
                    Paragraph(f"Total {_safe_p(bm['primary_metric'])}", cell_style),
                    Paragraph(f"{bm.get('primary_metric_total', 0):,.2f}", cell_style),
                ]
            )
            summary_rows.append(
                [
                    Paragraph(f"Average {_safe_p(bm['primary_metric'])}", cell_style),
                    Paragraph(f"{bm.get('primary_metric_average', 0):,.2f}", cell_style),
                ]
            )
        t = Table(summary_rows, colWidths=[3.55 * inch, 3.55 * inch])
        t.setStyle(
            TableStyle(
                [
                    ("BACKGROUND", (0, 0), (-1, 0), BRAND_NAVY),
                    ("ROWBACKGROUNDS", (0, 1), (-1, -1), [colors.white, ROW_ALT]),
                    ("GRID", (0, 0), (-1, -1), 0.5, BORDER_GRAY),
                    ("PADDING", (0, 0), (-1, -1), 6),
                ]
            )
        )
        story.append(t)
        story.append(Spacer(1, 10))

        num_stats = analysis.get("numeric_summaries") or []
        if num_stats:
            story.append(Paragraph("Numeric Column Statistics", h1_style))
            stat_rows = [
                [
                    Paragraph("<b>Column</b>", cell_hdr_style),
                    Paragraph("<b>Sum</b>", cell_hdr_style),
                    Paragraph("<b>Mean</b>", cell_hdr_style),
                    Paragraph("<b>Min</b>", cell_hdr_style),
                    Paragraph("<b>Max</b>", cell_hdr_style),
                    Paragraph("<b>Outliers</b>", cell_hdr_style),
                ]
            ]
            for ns in num_stats[:8]:
                stat_rows.append(
                    [
                        Paragraph(_safe_p(ns["column"]), cell_style),
                        Paragraph(f"{ns['sum']:,.2f}", cell_style),
                        Paragraph(f"{ns['mean']:,.2f}", cell_style),
                        Paragraph(f"{ns['min']:,.2f}", cell_style),
                        Paragraph(f"{ns['max']:,.2f}", cell_style),
                        Paragraph(str(ns["outlier_count"]), cell_style),
                    ]
                )
            nt = Table(
                stat_rows,
                colWidths=[1.6 * inch, 1.2 * inch, 1.1 * inch, 1.0 * inch, 1.1 * inch, 1.1 * inch],
            )
            nt.setStyle(
                TableStyle(
                    [
                        ("BACKGROUND", (0, 0), (-1, 0), BRAND_BLUE),
                        ("ROWBACKGROUNDS", (0, 1), (-1, -1), [colors.white, ROW_ALT]),
                        ("GRID", (0, 0), (-1, -1), 0.5, BORDER_GRAY),
                        ("PADDING", (0, 0), (-1, -1), 5),
                    ]
                )
            )
            story.append(nt)
            story.append(Spacer(1, 10))

        grouped = analysis.get("grouped_aggregations") or []
        for grp in grouped[:2]:
            rows = grp.get("rows") or []
            if not rows:
                continue
            story.append(Paragraph(f"{_safe_p(grp['metric_column'])} by {_safe_p(grp['group_column'])}", h1_style))
            g_rows = [
                [
                    Paragraph("<b>Group</b>", cell_hdr_style),
                    Paragraph("<b>Count</b>", cell_hdr_style),
                    Paragraph("<b>Total</b>", cell_hdr_style),
                    Paragraph("<b>Average</b>", cell_hdr_style),
                ]
            ]
            for r in rows[:10]:
                g_rows.append(
                    [
                        Paragraph(_safe_p(r["group"]), cell_style),
                        Paragraph(str(r["count"]), cell_style),
                        Paragraph(f"{r['sum']:,.2f}", cell_style),
                        Paragraph(f"{r['mean']:,.2f}", cell_style),
                    ]
                )
            gt = Table(g_rows, colWidths=[2.6 * inch, 1.2 * inch, 1.65 * inch, 1.65 * inch])
            gt.setStyle(
                TableStyle(
                    [
                        ("BACKGROUND", (0, 0), (-1, 0), BRAND_NAVY),
                        ("ROWBACKGROUNDS", (0, 1), (-1, -1), [colors.white, ROW_ALT]),
                        ("GRID", (0, 0), (-1, -1), 0.5, BORDER_GRAY),
                        ("PADDING", (0, 0), (-1, -1), 5),
                    ]
                )
            )
            story.append(gt)
            story.append(Spacer(1, 10))

    # Embedded Charts
    valid_charts = []
    for ch in input_data.charts:
        img_name = ch.get("image_file")
        if img_name:
            img_path = resolve_safe_path(charts_dir, img_name)
            if img_path.exists():
                valid_charts.append((ch, img_path))

    if valid_charts:
        story.append(PageBreak())
        section_heading = Paragraph("Generated Visualizations", h1_style)
        for idx, (ch, img_path) in enumerate(valid_charts):
            chart_title = Paragraph(f"<b>{_safe_p(ch.get('title', 'Chart'))}</b>", body_style)
            chart_img = RLImage(str(img_path), width=6.4 * inch, height=3.45 * inch, kind="proportional")
            chart_spacer = Spacer(1, 10)
            if idx == 0:
                story.append(KeepTogether([section_heading, chart_title, chart_img, chart_spacer]))
            else:
                story.append(KeepTogether([chart_title, chart_img, chart_spacer]))

    # Recommendations (prevent orphaned heading or isolated last item)
    if input_data.recommendations:
        rec_items = [Paragraph(f"{idx}. {_inline_rich_p(rec)}", body_style) for idx, rec in enumerate(input_data.recommendations, 1)]
        rec_heading = Paragraph("Actionable Recommendations", h1_style)
        if len(rec_items) <= 4:
            story.append(KeepTogether([rec_heading, *rec_items]))
        else:
            story.append(KeepTogether([rec_heading, rec_items[0]]))
            story.extend(rec_items[1:])

    # Source Citations
    if input_data.sources:
        story.append(Paragraph("Verified Research Sources", h1_style))
        src_rows = [
            [
                Paragraph("<b>#</b>", cell_hdr_style),
                Paragraph("<b>Source Title &amp; Snippet</b>", cell_hdr_style),
                Paragraph("<b>URL</b>", cell_hdr_style),
            ]
        ]
        for idx, src in enumerate(input_data.sources[:10], 1):
            src_rows.append(
                [
                    Paragraph(str(idx), cell_style),
                    Paragraph(
                        f"<b>{_safe_p(src.get('title'))}</b><br/>{_safe_p(src.get('snippet'))}",
                        cell_style,
                    ),
                    Paragraph(_safe_p(src.get("url")), cell_style),
                ]
            )
        st = Table(src_rows, colWidths=[0.4 * inch, 3.8 * inch, 3.1 * inch], repeatRows=1)
        st.setStyle(
            TableStyle(
                [
                    ("BACKGROUND", (0, 0), (-1, 0), BRAND_NAVY),
                    ("ROWBACKGROUNDS", (0, 1), (-1, -1), [colors.white, ROW_ALT]),
                    ("GRID", (0, 0), (-1, -1), 0.5, BORDER_GRAY),
                    ("VALIGN", (0, 0), (-1, -1), "TOP"),
                    ("PADDING", (0, 0), (-1, -1), 5),
                ]
            )
        )
        story.append(st)
        story.append(Spacer(1, 8))

    # Verification Status & Limitations (KeepTogether prevents single-line trailing orphan page)
    ver_flowables: List[Any] = [
        Paragraph("Verification Status & Limitations", h1_style),
        Paragraph(f"<b>Status:</b> {_safe_p(input_data.verification_status)}", body_style),
    ]
    for note in input_data.verification_notes:
        ver_flowables.append(Paragraph(f"• {_safe_p(note)}", small_style))
    story.append(KeepTogether(ver_flowables))

    doc = SimpleDocTemplate(
        str(target_path),
        pagesize=LETTER,
        leftMargin=0.60 * inch,
        rightMargin=0.60 * inch,
        topMargin=0.65 * inch,
        bottomMargin=0.65 * inch,
        title=input_data.title,
        author="AgentOS",
    )
    doc.build(story, onFirstPage=_draw_chrome, onLaterPages=_draw_chrome)
    return PDFReportOutput(
        ok=True,
        report_id=report_id,
        file_name=file_name,
        size_bytes=target_path.stat().st_size,
    )


async def run_pdf_report_generator(input_data: PDFReportInput) -> PDFReportOutput:
    """Generate a professional ReportLab PDF report asynchronously."""
    try:
        return await asyncio.to_thread(_build_pdf_sync, input_data)
    except Exception as exc:
        return PDFReportOutput(ok=False, error=f"PDF generation failed: {exc}")
