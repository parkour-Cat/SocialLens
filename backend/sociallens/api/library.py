"""Explicit saves. Cache pruning never removes these items."""

from typing import Annotated, Literal

from fastapi import APIRouter, Query, Request
from pydantic import BaseModel, ConfigDict, Field, StringConstraints

from ..research.library import MAX_TEXT, Library
from .deps import ok, state

router = APIRouter(prefix="/library", tags=["library"])

Kind = Literal["post", "comment", "transcript", "report", "note"]
Title = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=250)]
Content = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=MAX_TEXT)]
Tag = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=40)]
Tags = Annotated[list[Tag], Field(max_length=20)]


class NewItem(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    kind: Kind
    platform: str = Field("", max_length=48, pattern=r"^[a-z_]*$")
    post_id: str = Field("", max_length=256)
    source_id: str = Field("", max_length=300)
    title: Title
    content: Content
    note: str = Field("", max_length=8000)
    tags: Tags = Field(default_factory=list)
    url: str | None = Field(None, max_length=4096)


class EditItem(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    title: Title | None = None
    content: Content | None = None
    note: str | None = Field(None, max_length=8000)
    tags: Tags | None = None


@router.post("")
def save_item(request: Request, body: NewItem):
    """Save a selected excerpt with its source, tags and notes. Repeated saves preserve the first annotation."""
    return ok(Library(state(request).db).save(**body.model_dump()))


@router.get("")
def search_library(request: Request, q: str = Query("", max_length=200), platform: str | None = None,
                   kind: Kind | None = None, tag: str | None = None,
                   limit: int = Query(20, ge=1, le=100), offset: int = Query(0, ge=0)):
    """Find explicit saves, including Chinese substrings. Long text returns a matching excerpt."""
    return ok(Library(state(request).db).search(q=q, kind=kind, platform=platform, tag=tag, limit=limit, offset=offset))


@router.get("/{item_id}")
def get_saved_item(request: Request, item_id: int, start: int = Query(0, ge=0),
                   length: int = Query(MAX_TEXT, ge=1, le=MAX_TEXT)):
    """Read a saved item or a slice of a long transcript. next_start is null at the end."""
    return ok(Library(state(request).db).get(item_id, start, length))


@router.patch("/{item_id}")
def edit_saved_item(request: Request, item_id: int, body: EditItem):
    """Update your title, excerpt, notes or tags while keeping the original source."""
    return ok(Library(state(request).db).update(item_id, body.model_dump(exclude_unset=True)))


@router.delete("/{item_id}")
def delete_saved_item(request: Request, item_id: int):
    """Delete one saved item. The platform and the general cache are unaffected."""
    Library(state(request).db).delete(item_id)
    return ok({"id": item_id})
