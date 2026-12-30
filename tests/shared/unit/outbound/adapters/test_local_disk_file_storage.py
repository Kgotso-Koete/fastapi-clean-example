from pathlib import Path

import pytest

from app.base.core.common.ports.file_storage import FileContent
from app.base.core.common.ports.public_file_reader import PublicFile, PublicFileNotFoundError
from app.base.core.common.value_objects.storage_key import StorageKey
from app.base.core.common.value_objects.stored_file_name import StoredFileName
from app.shared.outbound.adapters.local_disk_file_storage import LocalDiskFileStorage

# The default storage: files in a folder on the server, needing nothing but the app
# (docs/plans/12-file-storage.md, Decisions 11, 12 and 27; FIL.D7.OP.J1.A1). Each test gets its
# own empty folder from pytest's tmp_path, so nothing touches the project's var/storage.
pytestmark = pytest.mark.story("FIL.D7.OP.J1.A1")

TONY = "users/e0000000-0000-4000-8000-000000000012"
NATASHA = "users/e0000000-0000-4000-8000-000000000013"
TONY_PICTURE = StorageKey(f"public/{TONY}/images/kq3V8sXw0bTzRm1aPj2LfY9c.jpg")
TONY_DOCUMENT = StorageKey(f"private/{TONY}/documents/Q8wErTy1UiOp2AsDf3GhJk4L.pdf")
NATASHA_CONTRACT = StorageKey(f"private/{NATASHA}/documents/Mw4Tq9Zc1RbXk7Ls2Hd8Vn0e.pdf")

PDF_BYTES = b"%PDF-1.7\n a tiny stand-in for a real document"
JPEG_BYTES = b"\xff\xd8\xff\xe0 a tiny stand-in for a real picture"


@pytest.fixture
def root(tmp_path: Path) -> Path:
    return tmp_path / "storage"


@pytest.fixture
def storage(root: Path) -> LocalDiskFileStorage:
    return LocalDiskFileStorage(root=root)


def names_in(folder: Path) -> list[str]:
    # A plain function, so the async tests don't block on reading a folder themselves.
    return sorted(path.name for path in folder.iterdir())


@pytest.mark.story("FIL.D3.US.J2.A3")
async def test_a_saved_private_file_downloads_byte_for_byte(storage: LocalDiskFileStorage) -> None:
    await storage.save(
        NATASHA_CONTRACT,
        PDF_BYTES,
        "application/pdf",
        download_name=StoredFileName("employment-contract.pdf"),
    )

    assert await storage.private_download(NATASHA_CONTRACT) == FileContent(content=PDF_BYTES)


@pytest.mark.story("FIL.D7.OP.J1.A2")
async def test_a_file_is_stored_at_its_key_under_the_root(storage: LocalDiskFileStorage, root: Path) -> None:
    # The key is the file's path under the folder (Decision 27), so `public/` and `private/` are
    # two folders an operator can open, and a database row points at a file they can find.
    await storage.save(TONY_PICTURE, JPEG_BYTES, "image/jpeg")
    await storage.save(NATASHA_CONTRACT, PDF_BYTES, "application/pdf")

    assert (root / TONY_PICTURE.value).read_bytes() == JPEG_BYTES
    assert (root / NATASHA_CONTRACT.value).read_bytes() == PDF_BYTES
    assert names_in(root) == ["private", "public"]


@pytest.mark.story("FIL.D5.AT.J1.A1")
async def test_a_stored_file_can_never_be_run(storage: LocalDiskFileStorage, root: Path) -> None:
    # OWASP: "Set the files permissions on the principle of least privilege". A stored file is
    # read, never run, so no execute bit is set for anyone, whatever an uploader sent.
    await storage.save(TONY_PICTURE, JPEG_BYTES, "image/jpeg")

    assert (root / TONY_PICTURE.value).stat().st_mode & 0o111 == 0


@pytest.mark.story("FIL.D3.US.J2.A4")
async def test_delete_removes_the_file(storage: LocalDiskFileStorage, root: Path) -> None:
    await storage.save(NATASHA_CONTRACT, PDF_BYTES, "application/pdf")

    await storage.delete(NATASHA_CONTRACT)

    assert not (root / NATASHA_CONTRACT.value).exists()


@pytest.mark.story("FIL.D3.US.J2.A4")
async def test_deleting_a_file_that_is_already_gone_does_nothing(storage: LocalDiskFileStorage) -> None:
    # A file is deleted after its row is (Decision 17), so a retry, or a crash before the first
    # attempt finished, must not fail on a file that isn't there.
    await storage.delete(NATASHA_CONTRACT)


@pytest.mark.story("FIL.D6.SY.J1.A1")
async def test_delete_owner_removes_the_owners_files_in_both_places_and_nobody_elses(
    storage: LocalDiskFileStorage, root: Path
) -> None:
    await storage.save(TONY_PICTURE, JPEG_BYTES, "image/jpeg")
    await storage.save(TONY_DOCUMENT, PDF_BYTES, "application/pdf")
    await storage.save(NATASHA_CONTRACT, PDF_BYTES, "application/pdf")

    await storage.delete_owner(TONY)

    assert not (root / "public" / TONY).exists()
    assert not (root / "private" / TONY).exists()
    assert (root / NATASHA_CONTRACT.value).read_bytes() == PDF_BYTES


@pytest.mark.story("FIL.D6.SY.J1.A1")
async def test_delete_owner_of_an_owner_with_no_files_does_nothing(storage: LocalDiskFileStorage) -> None:
    # Most accounts have no files, and their deletion still asks for their folder to go.
    await storage.delete_owner(TONY)


@pytest.mark.story("FIL.D5.AT.J1.A2")
async def test_delete_owner_refuses_a_folder_outside_the_root(storage: LocalDiskFileStorage, tmp_path: Path) -> None:
    precious = tmp_path / "precious.txt"
    precious.write_text("not the storage's to delete")

    with pytest.raises(ValueError, match="outside"):
        await storage.delete_owner("../..")

    assert precious.exists()


@pytest.mark.story("FIL.D5.AT.J1.A2")
async def test_save_refuses_a_key_that_a_link_leads_outside_the_root(
    storage: LocalDiskFileStorage, root: Path, tmp_path: Path
) -> None:
    # A key can't hold "..", but a folder inside the root could be a link to somewhere else.
    # The adapter checks where a path really leads, as Zulip's assert_is_local_storage_path does.
    outside = tmp_path / "outside"
    outside.mkdir()
    (root / "public" / "users").mkdir(parents=True)
    (root / "public" / "users" / "elsewhere").symlink_to(outside)

    with pytest.raises(ValueError, match="outside"):
        await storage.save(StorageKey("public/users/elsewhere/x.jpg"), JPEG_BYTES, "image/jpeg")

    assert names_in(outside) == []


@pytest.mark.story("FIL.D1.US.J1.A1")
def test_a_public_files_link_is_the_apps_files_route(storage: LocalDiskFileStorage) -> None:
    # On disk the app serves public files itself (Decision 15): `/files/` plus the key.
    assert storage.public_url(TONY_PICTURE) == f"/files/{TONY_PICTURE.value}"


@pytest.mark.story("FIL.D5.AT.J2.A1")
def test_a_private_file_has_no_public_link(storage: LocalDiskFileStorage) -> None:
    # A private file is only ever reached through its download route, which checks who asks.
    with pytest.raises(ValueError, match="private"):
        storage.public_url(NATASHA_CONTRACT)


# read_public: what the app's own `/files/{key}` route serves, on disk only (Decision 15). Every
# refusal is the same PublicFileNotFoundError, so the route answers 404 alike for a private file, a
# file of another type and a file that isn't there, and nobody learns which one they hit.


@pytest.mark.story("FIL.D1.US.J1.A2")
@pytest.mark.parametrize(
    ("extension", "content_type"),
    [(".jpg", "image/jpeg"), (".png", "image/png"), (".webp", "image/webp")],
)
async def test_a_public_picture_reads_back_with_the_type_its_extension_names(
    storage: LocalDiskFileStorage, extension: str, content_type: str
) -> None:
    # The app chose the extension itself, from the type detected at upload (Decision 12), so the
    # extension is trusted to name the type: the disk keeps no type of its own.
    key = StorageKey(f"public/{TONY}/images/kq3V8sXw0bTzRm1aPj2LfY9c{extension}")
    await storage.save(key, JPEG_BYTES, content_type)

    assert await storage.read_public(key) == PublicFile(content=JPEG_BYTES, content_type=content_type)


@pytest.mark.story("FIL.D5.AT.J2.A1")
async def test_read_public_refuses_a_private_file_that_is_there(storage: LocalDiskFileStorage) -> None:
    # natasha's contract is really on disk, so only the refusal of `private/` can stop it here.
    await storage.save(NATASHA_CONTRACT, PDF_BYTES, "application/pdf")

    with pytest.raises(PublicFileNotFoundError):
        await storage.read_public(NATASHA_CONTRACT)


@pytest.mark.story("FIL.D5.AT.J1.A1")
async def test_read_public_refuses_a_public_file_of_any_other_type(storage: LocalDiskFileStorage) -> None:
    # Only the three picture types are ever stored in public (Decision 13). Anything else found
    # there, such as a page dropped in by hand, is never served from the app's own address.
    page = StorageKey(f"public/{TONY}/images/kq3V8sXw0bTzRm1aPj2LfY9c.html")
    await storage.save(page, b"<script>alert(1)</script>", "text/html")

    with pytest.raises(PublicFileNotFoundError):
        await storage.read_public(page)


@pytest.mark.story("FIL.D1.US.J1.A2")
async def test_read_public_refuses_a_picture_that_is_not_there(storage: LocalDiskFileStorage) -> None:
    with pytest.raises(PublicFileNotFoundError):
        await storage.read_public(TONY_PICTURE)
