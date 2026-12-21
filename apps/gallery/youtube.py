import re
from urllib.parse import parse_qs, urlparse

_ID = re.compile(r"^[A-Za-z0-9_-]{11}$")


def youtube_id(url):
    """The 11-character video id from a YouTube watch, share, embed or Shorts link, or None."""
    try:
        parsed = urlparse((url or "").strip())
    except ValueError:
        return None
    if parsed.scheme not in ("http", "https"):
        return None
    host = (parsed.hostname or "").lower().removeprefix("www.").removeprefix("m.")
    parts = [p for p in parsed.path.split("/") if p]
    if host == "youtu.be":
        candidate = parts[0] if parts else ""
    elif host in ("youtube.com", "youtube-nocookie.com"):
        if parts[:1] == ["watch"]:
            candidate = parse_qs(parsed.query).get("v", [""])[0]
        elif parts[:1] in (["shorts"], ["embed"], ["live"]) and len(parts) > 1:
            candidate = parts[1]
        else:
            return None
    else:
        return None
    return candidate if _ID.match(candidate) else None


def embed_url(video_id):
    return f"https://www.youtube-nocookie.com/embed/{video_id}" if video_id else None


def thumbnail_url(video_id):
    return f"https://i.ytimg.com/vi/{video_id}/hqdefault.jpg" if video_id else None


def watch_url(video_id):
    return f"https://www.youtube.com/watch?v={video_id}" if video_id else None