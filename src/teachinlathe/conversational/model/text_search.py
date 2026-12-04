"""Finding a search's text in a program's name and operations: case-insensitive,
anywhere in the text."""


def matches(text: str, query: str) -> bool:
    """Whether ``query`` is in ``text``; an empty query is in everything."""
    return not query or query.casefold() in (text or "").casefold()


def match_parts(text: str, query: str) -> list[dict]:
    """``text`` cut where ``query`` is found in it: ``{"text", "match"}`` each,
    in order - the whole of it, unmatched, for an empty query."""
    text = text or ""
    if not query:
        return [{"text": text, "match": False}] if text else []
    folded, needle = text.casefold(), query.casefold()
    parts, start = [], 0
    # casefold keeps the lengths of the letters a lathe program's text has
    # (ASCII, the Romanian diacritics); where it does not, the text is unmarked
    if len(folded) != len(text):
        return [{"text": text, "match": needle in folded}]
    while True:
        found = folded.find(needle, start)
        if found < 0:
            break
        if found > start:
            parts.append({"text": text[start:found], "match": False})
        parts.append({"text": text[found:found + len(needle)], "match": True})
        start = found + len(needle)
    if start < len(text):
        parts.append({"text": text[start:], "match": False})
    return parts
