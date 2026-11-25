import json
import os
import re
import uuid
from dataclasses import dataclass
from pathlib import Path
from typing import Protocol
from urllib.parse import urlencode

import httpx

from app.file import BAD_FILE_TYPE, EMPTY_FILE, TOO_BIG, TYPES, FileRefused, _clean_name

# Only files the person picks for Folio. The email scopes are for the label.
SCOPE = "openid email https://www.googleapis.com/auth/drive.file"
_DRIVE_FILE_SCOPE = "https://www.googleapis.com/auth/drive.file"

_AUTH_URL = "https://accounts.google.com/o/oauth2/v2/auth"
_TOKEN_URL = "https://oauth2.googleapis.com/token"
_REVOKE_URL = "https://oauth2.googleapis.com/revoke"
_USERINFO_URL = "https://openidconnect.googleapis.com/v1/userinfo"
_FILES_URL = "https://www.googleapis.com/drive/v3/files"
_TIMEOUT = httpx.Timeout(60.0, connect=10.0)

_PDF = "application/pdf"
_XLSX = TYPES[".xlsx"]
# Google's own formats have no bytes of their own, so Google converts them.
EXPORTS = {
    "application/vnd.google-apps.document": (_PDF, ".pdf"),
    "application/vnd.google-apps.presentation": (_PDF, ".pdf"),
    "application/vnd.google-apps.spreadsheet": (_XLSX, ".xlsx"),
}
_EXTENSION_OF_TYPE = {content_type: extension for extension, content_type in TYPES.items()}

# The one place that decides where a saved report goes. A later choice of folder changes this.
REPORT_FOLDER = "Folio"
FOLDER_TYPE = "application/vnd.google-apps.folder"
GOOGLE_DOC = "application/vnd.google-apps.document"
# Google's multipart upload takes at most 5 MB. A larger file needs a resumable upload.
MAX_SAVE_BYTES = 5 * 1024 * 1024
_UPLOAD_URL = "https://www.googleapis.com/upload/drive/v3/files"

_ID = re.compile(r"^[A-Za-z0-9_-]{5,128}$")

NOT_CONNECTED = "Connect Google Drive first."
CANNOT_OPEN = "Folio cannot open that file. Pick it again in Google Drive."
DRIVE_DOWN = "Google Drive did not answer. Try again."
RECONNECT = "Folio can no longer reach your Google Drive. Connect it again, then save once more."
DRIVE_FULL = "Your Google Drive has no space left for this file."


class DriveError(Exception):
    """Google did not do what was asked."""


class DriveReconnect(DriveError):
    """The saved permission no longer works, so the person must connect again."""


class DriveMissing(DriveError):
    """The file is gone, or Folio was never given it."""


class DriveTooBig(DriveError):
    """The file passed the size limit."""


class DriveFull(DriveError):
    """Google refused the file because the person's storage is full."""


@dataclass(frozen=True)
class Granted:
    refresh_token: str
    email: str | None


@dataclass(frozen=True)
class DriveFile:
    id: str
    name: str
    mime_type: str
    size: int | None


@dataclass(frozen=True)
class SavedFile:
    id: str
    name: str
    url: str


class GoogleDrive(Protocol):
    def consent_url(self, state: str) -> str: ...

    def exchange_code(self, code: str) -> Granted: ...

    def refresh(self, refresh_token: str) -> tuple[str, int]: ...

    def metadata(self, access_token: str, file_id: str) -> DriveFile: ...

    def fetch(
        self, access_token: str, file_id: str, export_as: str | None, limit: int
    ) -> bytes: ...

    def revoke(self, token: str) -> None: ...

    def ensure_folder(self, access_token: str, name: str) -> str: ...

    def create_file(
        self,
        access_token: str,
        name: str,
        content_type: str,
        data: bytes,
        parent_id: str,
        convert_to: str | None,
    ) -> SavedFile: ...


def save_in_folder(
    drive: GoogleDrive,
    access_token: str,
    name: str,
    content_type: str,
    data: bytes,
    convert_to: str | None,
) -> SavedFile:
    """Put a file in the Folio folder, which is made the first time and reused after."""
    folder = drive.ensure_folder(access_token, REPORT_FOLDER)
    return drive.create_file(access_token, name, content_type, data, folder, convert_to)


def file_link(file_id: str, convert_to: str | None) -> str:
    if convert_to == GOOGLE_DOC:
        return f"https://docs.google.com/document/d/{file_id}/edit"
    return f"https://drive.google.com/file/d/{file_id}/view"


def valid_file_id(file_id: str) -> bool:
    return _ID.match(file_id) is not None


def plan_copy(meta: DriveFile, limit: int) -> tuple[str, str, str | None]:
    """The stored name, its content type, and what to ask Google to export, or a refusal."""
    name = _clean_name(meta.name)
    export = EXPORTS.get(meta.mime_type)
    if export is not None:
        export_as, extension = export
        stem = name if name != "" else "Drive file"
        if not stem.lower().endswith(extension):
            stem += extension
        return stem, export_as, export_as
    if meta.mime_type.startswith("application/vnd.google-apps."):
        raise FileRefused(BAD_FILE_TYPE)
    suffix = Path(name).suffix.lower() if name != "" else ""
    content_type = TYPES.get(suffix)
    if content_type is None:
        # A file named without its ending still has a type in Drive.
        extension = _EXTENSION_OF_TYPE.get(meta.mime_type)
        if extension is None:
            raise FileRefused(BAD_FILE_TYPE)
        name = (name if name != "" else "Drive file") + extension
        content_type = TYPES[extension]
    if meta.size is not None:
        if meta.size < 1:
            raise FileRefused(EMPTY_FILE)
        if meta.size > limit:
            raise FileRefused(TOO_BIG)
    return name, content_type, None


class FakeDrive:
    """Google in memory, for tests. Nothing here reaches the network."""

    def __init__(self) -> None:
        self.files: dict[str, tuple[DriveFile, bytes]] = {}
        self.refresh_token = "refresh-token-secret"
        self.email: str | None = "person@example.com"
        self.code_ok = True
        self.refresh_ok = True
        self.revoke_ok = True
        self.revoked: list[str] = []
        self.refreshed: list[str] = []
        self.folders: dict[str, dict] = {}
        self.uploads: list[dict] = []
        # Raised by the next write, to play a refused token or a Google outage.
        self.write_error: Exception | None = None

    def add(self, file_id: str, name: str, mime_type: str, data: bytes) -> None:
        self.files[file_id] = (DriveFile(file_id, name, mime_type, len(data)), data)

    def consent_url(self, state: str) -> str:
        return "https://accounts.invalid/consent?" + urlencode({"state": state})

    def exchange_code(self, code: str) -> Granted:
        if not self.code_ok or code != "good-code":
            raise DriveError("code refused")
        return Granted(self.refresh_token, self.email)

    def refresh(self, refresh_token: str) -> tuple[str, int]:
        self.refreshed.append(refresh_token)
        if not self.refresh_ok or refresh_token != self.refresh_token:
            raise DriveReconnect("refused")
        return "access-token-secret", 3599

    def metadata(self, access_token: str, file_id: str) -> DriveFile:
        found = self.files.get(file_id)
        if found is None:
            raise DriveMissing("missing")
        return found[0]

    def fetch(self, access_token: str, file_id: str, export_as: str | None, limit: int) -> bytes:
        found = self.files.get(file_id)
        if found is None:
            raise DriveMissing("missing")
        if len(found[1]) > limit:
            raise DriveTooBig("too big")
        return found[1]

    def revoke(self, token: str) -> None:
        if not self.revoke_ok:
            raise DriveError("revoke failed")
        self.revoked.append(token)

    def ensure_folder(self, access_token: str, name: str) -> str:
        if self.write_error is not None:
            raise self.write_error
        for folder_id, folder in self.folders.items():
            if folder["name"] == name and not folder["trashed"]:
                return folder_id
        folder_id = f"folder-{len(self.folders) + 1}"
        self.folders[folder_id] = {"name": name, "trashed": False}
        return folder_id

    def create_file(
        self,
        access_token: str,
        name: str,
        content_type: str,
        data: bytes,
        parent_id: str,
        convert_to: str | None,
    ) -> SavedFile:
        if self.write_error is not None:
            raise self.write_error
        file_id = f"file-{len(self.uploads) + 1}"
        self.uploads.append(
            {
                "id": file_id,
                "name": name,
                "content_type": content_type,
                "data": data,
                "parent": parent_id,
                "convert_to": convert_to,
            }
        )
        return SavedFile(file_id, name, file_link(file_id, convert_to))


class HttpDrive:
    def __init__(self, client_id: str, client_secret: str, redirect_uri: str) -> None:
        self._client_id = client_id
        self._client_secret = client_secret
        self._redirect_uri = redirect_uri

    def consent_url(self, state: str) -> str:
        query = urlencode(
            {
                "client_id": self._client_id,
                "redirect_uri": self._redirect_uri,
                "response_type": "code",
                "scope": SCOPE,
                "access_type": "offline",
                "prompt": "consent",
                "state": state,
            }
        )
        return f"{_AUTH_URL}?{query}"

    def _token(self, form: dict[str, str]) -> dict:
        try:
            response = httpx.post(
                _TOKEN_URL,
                data={"client_id": self._client_id, "client_secret": self._client_secret, **form},
                timeout=_TIMEOUT,
            )
        except httpx.HTTPError as error:
            raise DriveError(type(error).__name__) from None
        if response.status_code != 200:
            reason = ""
            try:
                reason = str(response.json().get("error", ""))
            except ValueError:
                pass
            if reason == "invalid_grant":
                raise DriveReconnect("invalid_grant")
            raise DriveError(f"token endpoint {response.status_code}")
        body = response.json()
        if not isinstance(body, dict):
            raise DriveError("token endpoint body")
        return body

    def exchange_code(self, code: str) -> Granted:
        body = self._token(
            {
                "grant_type": "authorization_code",
                "code": code,
                "redirect_uri": self._redirect_uri,
            }
        )
        refresh = body.get("refresh_token")
        access = body.get("access_token")
        if not isinstance(refresh, str) or not isinstance(access, str) or refresh == "":
            raise DriveError("no refresh token")
        # The person can untick the Drive box on Google's page, and the grant is then useless.
        if _DRIVE_FILE_SCOPE not in str(body.get("scope", "")).split():
            raise DriveError("drive scope not granted")
        return Granted(refresh, self._email(access))

    def _email(self, access_token: str) -> str | None:
        try:
            response = httpx.get(
                _USERINFO_URL,
                headers={"Authorization": f"Bearer {access_token}"},
                timeout=_TIMEOUT,
            )
            email = response.json().get("email") if response.status_code == 200 else None
        except (httpx.HTTPError, ValueError, AttributeError):
            return None
        return email if isinstance(email, str) and email != "" else None

    def refresh(self, refresh_token: str) -> tuple[str, int]:
        body = self._token({"grant_type": "refresh_token", "refresh_token": refresh_token})
        access = body.get("access_token")
        expires = body.get("expires_in")
        if not isinstance(access, str) or isinstance(expires, bool) or not isinstance(expires, int):
            raise DriveError("token body")
        return access, expires

    @staticmethod
    def _headers(access_token: str) -> dict[str, str]:
        return {"Authorization": f"Bearer {access_token}"}

    def metadata(self, access_token: str, file_id: str) -> DriveFile:
        try:
            response = httpx.get(
                f"{_FILES_URL}/{file_id}",
                params={"fields": "id,name,mimeType,size", "supportsAllDrives": "true"},
                headers=self._headers(access_token),
                timeout=_TIMEOUT,
            )
        except httpx.HTTPError as error:
            raise DriveError(type(error).__name__) from None
        if response.status_code in (403, 404):
            raise DriveMissing(str(response.status_code))
        if response.status_code != 200:
            raise DriveError(f"files {response.status_code}")
        body = response.json()
        name, mime = body.get("name"), body.get("mimeType")
        if not isinstance(name, str) or not isinstance(mime, str):
            raise DriveError("files body")
        raw = body.get("size")
        size = int(raw) if isinstance(raw, str) and raw.isdigit() else None
        return DriveFile(file_id, name, mime, size)

    def fetch(self, access_token: str, file_id: str, export_as: str | None, limit: int) -> bytes:
        if export_as is None:
            url, params = f"{_FILES_URL}/{file_id}", {"alt": "media"}
        else:
            url, params = f"{_FILES_URL}/{file_id}/export", {"mimeType": export_as}
        params["supportsAllDrives"] = "true"
        chunks: list[bytes] = []
        total = 0
        try:
            with httpx.stream(
                "GET",
                url,
                params=params,
                headers=self._headers(access_token),
                timeout=_TIMEOUT,
            ) as response:
                if response.status_code in (403, 404):
                    raise DriveMissing(str(response.status_code))
                if response.status_code != 200:
                    raise DriveError(f"download {response.status_code}")
                for chunk in response.iter_bytes():
                    total += len(chunk)
                    # The size in the metadata can be wrong or absent, so the stream is counted.
                    if total > limit:
                        raise DriveTooBig("too big")
                    chunks.append(chunk)
        except httpx.HTTPError as error:
            raise DriveError(type(error).__name__) from None
        return b"".join(chunks)

    def revoke(self, token: str) -> None:
        try:
            httpx.post(_REVOKE_URL, data={"token": token}, timeout=_TIMEOUT)
        except httpx.HTTPError as error:
            raise DriveError(type(error).__name__) from None

    def _call(self, method: str, url: str, access_token: str, **kwargs) -> dict:
        try:
            response = httpx.request(
                method, url, headers=self._headers(access_token), timeout=_TIMEOUT, **kwargs
            )
        except httpx.HTTPError as error:
            raise DriveError(type(error).__name__) from None
        if response.status_code != 200:
            raise _write_failure(response)
        body = response.json()
        if not isinstance(body, dict):
            raise DriveError("files body")
        return body

    def ensure_folder(self, access_token: str, name: str) -> str:
        # Under drive.file the search sees the folders this app made, so a folder with the same
        # name made by hand is not found and a second one is made next to it.
        query = (
            f"name = '{_quoted(name)}' and mimeType = '{FOLDER_TYPE}' "
            "and trashed = false and 'root' in parents"
        )
        found = self._call(
            "GET",
            _FILES_URL,
            access_token,
            params={"q": query, "fields": "files(id)", "pageSize": "1", "spaces": "drive"},
        )
        files = found.get("files")
        if isinstance(files, list) and files and isinstance(files[0], dict):
            existing = files[0].get("id")
            if isinstance(existing, str) and existing != "":
                return existing
        created = self._call(
            "POST",
            _FILES_URL,
            access_token,
            params={"fields": "id"},
            json={"name": name, "mimeType": FOLDER_TYPE},
        )
        folder_id = created.get("id")
        if not isinstance(folder_id, str) or folder_id == "":
            raise DriveError("folder body")
        return folder_id

    def create_file(
        self,
        access_token: str,
        name: str,
        content_type: str,
        data: bytes,
        parent_id: str,
        convert_to: str | None,
    ) -> SavedFile:
        metadata: dict = {"name": name, "parents": [parent_id]}
        if convert_to is not None:
            metadata["mimeType"] = convert_to
        boundary = uuid.uuid4().hex
        body = b"".join(
            [
                f"--{boundary}\r\nContent-Type: application/json; charset=UTF-8\r\n\r\n".encode(),
                json.dumps(metadata).encode("utf-8"),
                f"\r\n--{boundary}\r\nContent-Type: {content_type}\r\n\r\n".encode(),
                data,
                f"\r\n--{boundary}--".encode(),
            ]
        )
        created = self._upload(access_token, boundary, body)
        file_id = created.get("id")
        if not isinstance(file_id, str) or file_id == "":
            raise DriveError("file body")
        link = created.get("webViewLink")
        url = link if isinstance(link, str) and link.startswith("https://") else None
        return SavedFile(file_id, name, url or file_link(file_id, convert_to))

    def _upload(self, access_token: str, boundary: str, body: bytes) -> dict:
        try:
            response = httpx.request(
                "POST",
                _UPLOAD_URL,
                params={"uploadType": "multipart", "fields": "id,name,webViewLink"},
                headers={
                    **self._headers(access_token),
                    "Content-Type": f"multipart/related; boundary={boundary}",
                },
                content=body,
                timeout=_TIMEOUT,
            )
        except httpx.HTTPError as error:
            raise DriveError(type(error).__name__) from None
        if response.status_code != 200:
            raise _write_failure(response)
        parsed = response.json()
        if not isinstance(parsed, dict):
            raise DriveError("file body")
        return parsed


def _quoted(value: str) -> str:
    return value.replace("\\", "\\\\").replace("'", "\\'")


def _write_failure(response: httpx.Response) -> DriveError:
    reasons: list[str] = []
    try:
        errors = response.json().get("error", {}).get("errors", [])
        reasons = [str(item.get("reason", "")) for item in errors if isinstance(item, dict)]
    except (ValueError, AttributeError):
        pass
    if response.status_code == 401 or (
        response.status_code == 403 and {"insufficientPermissions", "authError"} & set(reasons)
    ):
        return DriveReconnect(f"write {response.status_code}")
    if "storageQuotaExceeded" in reasons:
        return DriveFull("quota")
    return DriveError(f"write {response.status_code}")


def open_drive() -> GoogleDrive:
    client_id = os.environ.get("DRIVE_CLIENT_ID", "").strip()
    client_secret = os.environ.get("DRIVE_CLIENT_SECRET", "").strip()
    origin = os.environ.get("FRONTEND_ORIGIN", "").strip().rstrip("/")
    if client_id == "" or client_secret == "" or origin == "":
        raise RuntimeError("Google Drive is not configured")
    return HttpDrive(client_id, client_secret, origin + "/api/integrations/drive/callback")
