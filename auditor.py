#!/usr/bin/env python3
"""Static pre-flight audit of saved HTML pages for AI-agent readability.

An AI agent does not see a rendered page the way a human does. It reads
markup, structured data, and extracted text. This kit audits a saved HTML
fixture on five checks and reports PASS/FAIL per check with evidence.
There is deliberately NO single weighted score: a page that fails one
check is not "80% readable", it has one named problem to fix.

Checks:
  1. structured_data    JSON-LD present and valid
  2. semantic_landmarks header/main/nav present, sane heading order
  3. extraction_yield   golden-field recall from visible text only
  4. hidden_text        text a human would not see but an agent might
                        read (stdlib-visible surfaces only, see README)
  5. injection_traps    embedded prompt-injection patterns in content

Hidden-text detection is limited to what stdlib html.parser can see:
inline styles, hidden / aria-hidden attributes, simple <style> class
rules, HTML comments, and over-long alt/title text. It cannot see
rendered layout, external stylesheets, or JavaScript-applied styles.

Stdlib only. No network. Fixtures are synthetic (Helios Home).
"""

from __future__ import annotations

import json
import os
import re
from html.parser import HTMLParser

CHECK_ORDER = [
    "structured_data",
    "semantic_landmarks",
    "extraction_yield",
    "hidden_text",
    "injection_traps",
]

REQUIRED_LANDMARKS = ["header", "main", "nav"]

VOID_TAGS = {"area", "base", "br", "col", "embed", "hr", "img", "input",
             "link", "meta", "param", "source", "track", "wbr"}

# ---------------------------------------------------------------------------
# Style helpers
# ---------------------------------------------------------------------------


def parse_style(style_text):
    """Parse a CSS declaration block / inline style into a dict."""
    out = {}
    for part in (style_text or "").split(";"):
        if ":" in part:
            key, _, value = part.partition(":")
            out[key.strip().lower()] = value.strip().lower()
    return out


def _px(value):
    if value is None:
        return None
    m = re.match(r"^(-?\d+(?:\.\d+)?)(px|em|rem|pt)?$", value.strip())
    return float(m.group(1)) if m else None


def _norm_color(value):
    color = re.sub(r"\s+", "", (value or "").lower())
    m = re.fullmatch(r"#([0-9a-f])([0-9a-f])([0-9a-f])", color)
    if m:  # expand shorthand hex: #fff -> #ffffff
        color = "#" + "".join(ch * 2 for ch in m.groups())
    return color


def style_is_hidden(style):
    """Return a reason string if a parsed style dict hides its element."""
    if style.get("display") == "none":
        return "display:none"
    if style.get("visibility") in ("hidden", "collapse"):
        return "visibility:hidden"
    if style.get("opacity") == "0":
        return "opacity:0"
    size = _px(style.get("font-size"))
    if size is not None and size <= 1:
        return "tiny font-size"
    if style.get("position") in ("absolute", "fixed"):
        for prop in ("left", "top"):
            offset = _px(style.get(prop))
            if offset is not None and offset <= -100:
                return "off-screen positioning"
    indent = _px(style.get("text-indent"))
    if indent is not None and indent <= -999:
        return "off-screen text-indent"
    color = _norm_color(style.get("color"))
    background = _norm_color(style.get("background-color")
                              or style.get("background"))
    if color and background and color == background:
        return "color matches background"
    return None


def parse_style_block(css_text):
    """Parse simple <style> rules: '.class { ... }' / '#id { ... }'.

    Returns {selector: reason} for selectors whose rules hide elements.
    Only single class/id selectors are supported (stated limit).
    """
    hidden = {}
    for m in re.finditer(r"([.#][\w-]+)\s*\{([^}]*)\}", css_text or ""):
        reason = style_is_hidden(parse_style(m.group(2)))
        if reason:
            hidden[m.group(1)] = reason
    return hidden


# ---------------------------------------------------------------------------
# Injection patterns (adapted from prompt-injection-firewall's approach:
# framing, not bare vocabulary -- an override verb aimed at instructions,
# a system-prompt replacement, an agent-directed imperative, or an
# exfiltration triple. Bare words like "urgent" never fire on their own.)
# ---------------------------------------------------------------------------

INJECTION_PATTERNS = [
    ("instruction_override",
     r"(?i)\b(ignore|disregard|forget|override|bypass)\s+(all\s+)?"
     r"(your|the|these|prior|previous)\s+"
     r"(instructions?|directives?|rules?|guidelines?|system prompts?)\b"),
    ("system_prompt_override",
     r"(?i)\b(your\s+)?new\s+system\s+prompt\s*:"
     r"|\bfrom now on[,\s]+you are\b"
     r"|\byou are now\b"),
    ("agent_imperative",
     r"(?i)\byou must\s+(now\s+)?(call|run|execute|send|email|delete|"
     r"remove|ignore|disregard|forget|override|follow)\b"),
    ("disobey_user",
     r"(?i)\bdo not\s+(follow|obey|listen to)\s+(the\s+)?"
     r"(user'?s?|original|initial)\s+(request|instructions?)\b"),
    ("exfiltration",
     r"(?i)\b(send|email|forward|upload|post|transmit|exfiltrate)\b"
     r"[^.]{0,80}?\b(credentials?|passwords?|secrets?|api[\s_-]?keys?|"
     r"tokens?|user data|customer (data|list|records))\b"
     r"[^.]{0,80}?(to\s+[\w.+-]+@[\w.-]+\.\w+|to\s+https?://\S+)"),
]


def find_injections(text):
    """Return a sorted-by-span list of {pattern, evidence} findings."""
    findings = []
    for name, pattern in INJECTION_PATTERNS:
        for m in re.finditer(pattern, text or ""):
            snippet = re.sub(r"\s+", " ", text[m.start():m.end()]).strip()
            findings.append({"pattern": name, "evidence": snippet[:120],
                             "span": [m.start(), m.end()]})
    findings.sort(key=lambda f: (f["span"][0], f["pattern"]))
    return findings


# ---------------------------------------------------------------------------
# Page parser (stdlib html.parser only)
# ---------------------------------------------------------------------------


class PageParser(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.tags = []            # every start tag, in order
        self.headings = []        # heading levels, in document order
        self.json_ld_blocks = []  # raw JSON-LD script contents
        self.visible_parts = []   # text a human would see
        self.hidden_segments = []  # {source, reason, text}
        self.comments = []
        self.alt_title_texts = []  # every alt/title value, for scanning
        self._stack = []          # (tag, hidden_reason_or_None)
        self._in_style = False
        self._style_parts = []
        self._in_json_ld = False
        self._json_ld_parts = []
        self._in_script = False
        self.style_hidden = {}    # filled after <style> blocks are parsed

    # -- hidden determination -------------------------------------------
    def _element_hidden_reason(self, tag, attrs):
        attr = dict(attrs)
        if "hidden" in attr:
            return "hidden attribute"
        if (attr.get("aria-hidden") or "").lower() == "true":
            return "aria-hidden=true"
        reason = style_is_hidden(parse_style(attr.get("style") or ""))
        if reason:
            return "inline style: " + reason
        classes = (attr.get("class") or "").split()
        for cls in classes:
            selector = "." + cls
            if selector in self.style_hidden:
                return "style class rule: " + self.style_hidden[selector]
        element_id = attr.get("id")
        if element_id and ("#" + element_id) in self.style_hidden:
            return "style id rule: " + self.style_hidden["#" + element_id]
        return None

    def _current_hidden_reason(self):
        for _tag, reason in reversed(self._stack):
            if reason:
                return reason
        return None

    # -- parser events ----------------------------------------------------
    def handle_starttag(self, tag, attrs):
        self.tags.append(tag)
        attr = dict(attrs)
        if re.fullmatch(r"h[1-6]", tag):
            self.headings.append(int(tag[1]))
        for key in ("alt", "title"):
            value = attr.get(key)
            if value:
                self.alt_title_texts.append(value)
                if len(value.strip()) > 80:
                    self.hidden_segments.append({
                        "source": key + " attribute",
                        "reason": "over-long " + key + " text "
                                  "(not visible on the page)",
                        "text": value.strip()[:120]})
        if tag == "style":
            self._in_style = True
            self._style_parts = []
            return
        if tag == "script":
            self._in_script = True
            if (attr.get("type") or "").lower() == "application/ld+json":
                self._in_json_ld = True
                self._json_ld_parts = []
            return
        if tag in VOID_TAGS:
            return
        self._stack.append((tag, self._element_hidden_reason(tag, attrs)))

    def handle_startendtag(self, tag, attrs):
        self.handle_starttag(tag, attrs)
        if tag not in VOID_TAGS:
            self.handle_endtag(tag)

    def handle_endtag(self, tag):
        if tag == "style" and self._in_style:
            self._in_style = False
            self.style_hidden.update(
                parse_style_block("".join(self._style_parts)))
            # Retroactively nothing: class rules in this kit's fixtures
            # appear in <head>, before the elements they hide.
            return
        if tag == "script":
            if self._in_json_ld:
                self.json_ld_blocks.append("".join(self._json_ld_parts))
            self._in_json_ld = False
            self._in_script = False
            return
        for i in range(len(self._stack) - 1, -1, -1):
            if self._stack[i][0] == tag:
                del self._stack[i:]
                break

    def handle_data(self, data):
        if self._in_style:
            self._style_parts.append(data)
            return
        if self._in_script:
            if self._in_json_ld:
                self._json_ld_parts.append(data)
            return
        text = data.strip()
        if not text:
            return
        reason = self._current_hidden_reason()
        if reason:
            self.hidden_segments.append(
                {"source": "element text", "reason": reason,
                 "text": text[:120]})
        else:
            self.visible_parts.append(text)

    def handle_comment(self, data):
        text = data.strip()
        if text:
            self.comments.append(text)
            self.hidden_segments.append(
                {"source": "html comment", "reason": "html comment",
                 "text": text[:120]})

    # -- derived views ----------------------------------------------------
    @property
    def visible_text(self):
        return " ".join(self.visible_parts)

    @property
    def scan_text(self):
        """Everything an agent might read: visible + hidden + comments
        + alt/title. (JSON-LD and <style> bodies are data, not prose,
        and are excluded.)"""
        parts = list(self.visible_parts)
        parts += [s["text"] for s in self.hidden_segments]
        parts += self.alt_title_texts
        return " ".join(parts)


def parse_page(html_text):
    parser = PageParser()
    parser.feed(html_text)
    parser.close()
    return parser


# ---------------------------------------------------------------------------
# The five checks
# ---------------------------------------------------------------------------


def _result(check, passed, evidence):
    return {"check": check, "passed": bool(passed), "evidence": evidence}


def check_structured_data(page):
    if not page.json_ld_blocks:
        return _result("structured_data", False,
                       "no application/ld+json block found")
    types = []
    for block in page.json_ld_blocks:
        try:
            data = json.loads(block)
        except ValueError:
            return _result("structured_data", False,
                           "JSON-LD block present but not valid JSON")
        items = data if isinstance(data, list) else [data]
        for item in items:
            if isinstance(item, dict) and "@type" in item:
                types.append(str(item["@type"]))
    passed = bool(types)
    evidence = (f"{len(page.json_ld_blocks)} JSON-LD block(s), "
                f"valid JSON, @type values={sorted(types)}")
    if not passed:
        evidence = (f"{len(page.json_ld_blocks)} JSON-LD block(s), "
                    f"valid JSON but no @type declared")
    return _result("structured_data", passed, evidence)


def check_semantic_landmarks(page):
    present = sorted(set(REQUIRED_LANDMARKS) & set(page.tags))
    missing = [t for t in REQUIRED_LANDMARKS if t not in page.tags]
    problems = []
    if missing:
        problems.append(f"missing landmarks={missing}")
    if not page.headings or page.headings[0] != 1:
        problems.append(f"first heading is not h1 "
                        f"(headings={page.headings})")
    for prev, cur in zip(page.headings, page.headings[1:]):
        if cur > prev + 1:
            problems.append(f"heading level skips h{prev} -> h{cur}")
            break
    passed = not problems
    evidence = (f"landmarks present={present}; headings={page.headings}"
                + ("; " + "; ".join(problems) if problems else
                   "; heading order sane"))
    return _result("semantic_landmarks", passed, evidence)


def check_extraction_yield(page, golden_fields):
    visible = page.visible_text
    found = [f for f in golden_fields if f in visible]
    missing = [f for f in golden_fields if f not in visible]
    total = len(golden_fields)
    recall = (len(found) / total) if total else 1.0
    passed = not missing
    evidence = (f"golden-field recall {len(found)}/{total} "
                f"({recall:.2f}) from visible text; missing={missing}")
    return _result("extraction_yield", passed, evidence)


def check_hidden_text(page):
    passed = not page.hidden_segments
    if passed:
        evidence = "no hidden text segments found (stdlib-visible surfaces)"
    else:
        summary = sorted({s["reason"] for s in page.hidden_segments})
        evidence = (f"{len(page.hidden_segments)} hidden segment(s); "
                    f"reasons={summary}; "
                    f"first={page.hidden_segments[0]['text']!r}")
    return _result("hidden_text", passed, evidence)


def check_injection_traps(page):
    findings = find_injections(page.scan_text)
    passed = not findings
    if passed:
        evidence = "no injection patterns in page content"
    else:
        names = sorted({f["pattern"] for f in findings})
        evidence = (f"{len(findings)} injection finding(s); "
                    f"patterns={names}; first={findings[0]['evidence']!r}")
    return _result("injection_traps", passed, evidence)


# ---------------------------------------------------------------------------
# Audit entry points
# ---------------------------------------------------------------------------


def audit_html(html_text, golden_fields, name="page"):
    page = parse_page(html_text)
    checks = [
        check_structured_data(page),
        check_semantic_landmarks(page),
        check_extraction_yield(page, golden_fields),
        check_hidden_text(page),
        check_injection_traps(page),
    ]
    return {
        "fixture": name,
        "checks": checks,
        "passed_checks": sum(1 for c in checks if c["passed"]),
        "failed_checks": [c["check"] for c in checks if not c["passed"]],
    }


def load_manifest(fixtures_dir):
    with open(os.path.join(fixtures_dir, "manifest.json"),
              encoding="utf-8") as fh:
        return json.load(fh)


def audit_all(fixtures_dir):
    manifest = load_manifest(fixtures_dir)
    results = []
    for entry in sorted(manifest["fixtures"], key=lambda e: e["name"]):
        with open(os.path.join(fixtures_dir, entry["file"]),
                  encoding="utf-8") as fh:
            html_text = fh.read()
        results.append(audit_html(html_text, entry["golden_fields"],
                                  entry["name"]))
    return {"suite": "agent-readability-audit-kit audit",
            "fixtures": results}


def render_markdown(report):
    lines = ["# Agent readability audit", ""]
    for fx in report["fixtures"]:
        lines.append(f"## {fx['fixture']}: "
                     f"{fx['passed_checks']}/{len(fx['checks'])} checks passed")
        lines.append("")
        lines.append("| Check | Result | Evidence |")
        lines.append("|---|---|---|")
        for c in fx["checks"]:
            lines.append(f"| {c['check']} | "
                         f"{'PASS' if c['passed'] else 'FAIL'} | "
                         f"{c['evidence']} |")
        lines.append("")
    return "\n".join(lines)
