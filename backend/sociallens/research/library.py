"""Small SQLite library for explicit saves, with literal CJK search and bounded previews."""

from __future__ import annotations

import hashlib
import json
from datetime import UTC, datetime
from typing import Any

from ..models.errors import ErrorCode, SocialLensError
from ..storage.db import Database
from .common import clean_url

MAX_TEXT = 5_000_000


def _encode(tags: list[str]) -> str:
    return json.dumps(list(dict.fromkeys(tags)), ensure_ascii=False)


def _item(row) -> dict:
    if row is None:
        raise SocialLensError(ErrorCode.NOT_FOUND, "Saved item not found")
    return {**row, "tags": json.loads(row["tags"])}


class Library:
    def __init__(self, db: Database):
        self.db = db

    def save(self, *, kind: str, title: str, content: str, note: str, tags: list[str],
             platform: str, post_id: str, source_id: str, url: str | None) -> dict:
        # Preserve an existing annotation on a second click. A new report or
        # subtitle version can be saved separately even for the same post.
        if not source_id:
            source_id = post_id if kind == "post" and post_id else hashlib.sha256(
                (title + "\n" + content).encode()
            ).hexdigest()
        key = kind, platform, post_id, source_id
        now = datetime.now(UTC).isoformat()
        with self.db.lock, self.db.conn as conn:
            cur = conn.execute(
                """INSERT INTO library_items(kind,platform,post_id,source_id,url,title,content,note,tags,created_at,updated_at)
                   VALUES(?,?,?,?,?,?,?,?,?,?,?) ON CONFLICT(kind,platform,post_id,source_id) DO NOTHING""",
                (*key, clean_url(url), title, content, note, _encode(tags), now, now),
            )
            found = conn.execute(
                "SELECT * FROM library_items WHERE kind=? AND platform=? AND post_id=? AND source_id=?", key
            ).fetchone()
            return {**_item(found), "created": cur.rowcount == 1}

    def get(self, item_id: int, start=0, length=MAX_TEXT) -> dict:
        with self.db.lock:
            found = self.db.conn.execute("SELECT * FROM library_items WHERE id=?", (item_id,)).fetchone()
        item = _item(found)
        size = len(item["content"])
        end = start + length
        return {**item, "content": item["content"][start:end], "content_length": size, "start": start,
                "next_start": end if end < size else None}

    def search(self, *, q: str, kind: str | None, platform: str | None, tag: str | None,
               limit: int, offset: int) -> dict:
        clauses, args = [], {}
        for key, value in (("kind", kind), ("platform", platform)):
            if value:
                clauses.append(f"{key}=:{key}")
                args[key] = value
        if tag:
            clauses.append("EXISTS (SELECT 1 FROM json_each(tags) WHERE lower(value)=lower(:tag))")
            args["tag"] = tag.strip()
        args["q"] = q.strip()
        if args["q"]:
            clauses.append("(" + " OR ".join(
                f"instr(lower({key}), lower(:q))>0" for key in ("title", "content", "note", "tags", "post_id")
            ) + ")")
        where = " WHERE " + " AND ".join(clauses) if clauses else ""
        with self.db.lock:
            total = self.db.conn.execute("SELECT COUNT(*) FROM library_items" + where, args).fetchone()[0]
            # Avoid sending entire transcripts to a model or the list view.
            rows = self.db.conn.execute(
                """SELECT id,kind,platform,post_id,source_id,url,title,tags,created_at,updated_at,
                          length(content) AS content_length,
                          CASE WHEN :q != '' THEN nullif(instr(lower(content),lower(:q)),0)-1 END AS match_start,
                          max(0,instr(lower(content),lower(:q))-66) AS snippet_start,
                          substr(note,max(1,instr(lower(note),lower(:q))-35),120) AS note,
                          substr(content,max(1,instr(lower(content),lower(:q))-65),220) AS snippet
                   FROM library_items""" + where + " ORDER BY updated_at DESC, id DESC LIMIT :limit OFFSET :offset",
                {**args, "limit": limit, "offset": offset},
            ).fetchall()
        return {"items": [_item(row) for row in rows], "total": total, "offset": offset, "limit": limit}

    def update(self, item_id: int, changes: dict[str, Any]) -> dict:
        fields = {key: v for key, v in changes.items() if key in ("title", "note", "content", "tags") and v is not None}
        if "tags" in fields:
            fields["tags"] = _encode(fields["tags"])
        if fields:
            fields["updated_at"] = datetime.now(UTC).isoformat()
            parts = ", ".join(f"{key}=?" for key in fields)
            with self.db.lock, self.db.conn as conn:
                conn.execute(f"UPDATE library_items SET {parts} WHERE id=?", (*fields.values(), item_id))
        return self.get(item_id)

    def delete(self, item_id: int) -> None:
        with self.db.lock, self.db.conn as conn:
            if not conn.execute("DELETE FROM library_items WHERE id=?", (item_id,)).rowcount:
                raise SocialLensError(ErrorCode.NOT_FOUND, "Saved item not found")
