# Олимп Класс: protocol between the program and the site

The program on a pupil's computer talks only to `https://olymp.oshsu.kg` over HTTPS (port 443). No WebSocket: the
university proxy cuts it. Every call is a short HTTP request; the program decides how often to ask from the answers.
Inside a school or university network the screen, input, small screenshots and files go straight between the
teacher and the pupil's computer (see Direct link); the site only introduces them, and carries everything itself
only when no direct path opens.

All agent calls are under `/pc/api/`, JSON in UTF-8 unless said otherwise. After pairing every call carries
`Authorization: Bearer <token>`.

## Pairing

`POST /pc/api/pair`

```json
{"code": "123456", "name": "ПК-01", "machine": "5f0c…guid", "os": "Windows 11 Pro 23H2", "version": "1.0.0"}
```

- `200 {"token": "…", "id": 17, "name": "ПК-01", "owner": "Карабаев С.Э."}`
- `400 {"error": "Неверный код"}`: the text is shown to the person as is.
- `429 {"error": "Слишком много попыток. Подождите минуту."}`

The same `machine` paired again to the same teacher keeps its computer record and gets a new token.

## Poll

`POST /pc/api/poll`

```json
{"user": "ivanov", "os": "Windows 11 Pro 23H2", "version": "1.0.0", "lan": "192.168.1.23",
 "mac": "00:1A:2B:3C:4D:5E", "net": "192.168.1.0/24", "screen": [1920, 1080], "locked": true, "done": [12, 13]}
```

- `update_error` (only after a failed update): why, in a few words, for the teacher's tile.
- `mac`, `net`: the network card behind `lan` and its network, for «Включить». The site also keeps the address it
  sees the computer from, so a 192.168.1.0/24 at one school is not taken for the same network at another.

- `user`: the Windows user signed in at the console, `""` when nobody is.
- `locked`: whether the lock screen is shown now.
- `done`: ids of the commands carried out since the last poll.

Answer `200`:

```json
{"interval": 15, "watched": false, "thumb": 0, "live": null, "locked": false, "commands": []}
```

- `interval`: seconds until the next poll (15 while nobody watches, 2 while the teacher's page is open).
- `thumb`: seconds between small screenshots, `0` = do not send.
- `live`: `null`, or `{"session": "a1b2c3", "fps": 5}` while somebody controls this computer (see Live control).
- `locked`: the state the computer must be in. The program keeps it on disk, so the lock holds after a reboot and
  without the network.
- `commands`: carried out once each, then their ids go into the next `done`:
  - `{"id": 12, "kind": "message", "text": "…", "full": false}`: a window with the text; `full` = over the whole screen.
  - `{"id": 13, "kind": "clipboard", "text": "…"}`: put the text into the clipboard of the signed-in user.
  - `{"id": 14, "kind": "file", "file": 5, "name": "задание.docx", "size": 12345}`: download (below) and save into
    `C:\Users\Public\Desktop\От учителя\`; an existing name gets ` (2)`, ` (3)`…
  - `{"id": 15, "kind": "power", "mode": "shutdown" | "restart"}`: Windows shows its notice with the reason and
    switches off or restarts in 15 s. Sent only to a computer that is on, only once (no `done` needed), and dropped
    when older than 2 minutes, so a computer that missed it does not switch off when it comes back.
  - `{"id": 16, "kind": "wake", "macs": ["AA:BB:CC:DD:EE:01"], "net": "192.168.1.0/24"}`: send magic packets
    (6 × FF, then the MAC 16 times) to UDP 9 and 7 at the network's broadcast address and 255.255.255.255, three
    times. Given once. The site picks a computer that is on, in the same `net` behind the same outside address.

- `rtc`: offers of a direct link, `[{"id": "9f2c…", "sdp": "v=0…"}]`, each given once (see Direct link).
- `update` (only when there is one, and only in this computer's turn: computers are split into 6 groups, a group per
  5 minutes, so a class does not download it at once): `{"version": "1.0.7", "url": "https://github.com/samat90/
  olymp.oshsu.kg/releases/download/klass-1.0.7/OlympKlass.exe", "sha256": "…", "size": 49841535}`. The program takes
  it when `version` is higher than its own and nobody controls the screen: downloads it from the GitHub release only,
  checks size, `MZ` and SHA-256, renames its running exe to `OlympKlass.old.exe`, puts the new one in place and exits;
  the service manager starts it again 5 s later. A failed try waits an hour. The site reads the latest release and the
  asset's SHA-256 from the GitHub API at most once an hour.

`401 {"error": "unpaired"}`: the computer was removed on the site. The program forgets its token and stops; it is
paired again only by an administrator of the computer.

## Latest program

`GET /pc/api/version` (no token) → the same object as `update`, or `{}`. The teacher's copy uses it to update itself.

## Small screenshot

`POST /pc/api/thumb`, body: a JPEG (`Content-Type: image/jpeg`), at most 320 px wide and 64 KB → `204`.

## File

`GET /pc/api/file/<file>` → the file. `404` when the file is not meant for this computer.

## Live control

While `live` is set the program sends its screen and takes input:

`POST /pc/api/frame?session=<session>&w=<screen width>&h=<screen height>`, body `application/octet-stream`:
the changed tiles, possibly none. Each tile is a record:

| field | type |
|---|---|
| x, y, w, h | uint16, little endian, pixels of the screen |
| length | uint32, little endian |
| data | `length` bytes of JPEG |

The screen is cut into tiles of 128 × 128 (the last ones in a row or column are smaller). The first request of a
session and any request after `"key": true` carries every tile.

Answer `200`:

```json
{"live": true, "key": false, "events": [{"t": "move", "x": 100, "y": 200}]}
```

`{"live": false}` ends the session. One request at a time; at most `fps` a second, and at least once a second even
when nothing changed, because the answer brings the input.

Input events, in screen pixels:

- `{"t": "move", "x": 100, "y": 200}`
- `{"t": "down", "b": 0}`, `{"t": "up", "b": 0}`: 0 left, 1 middle, 2 right
- `{"t": "wheel", "d": -120}`
- `{"t": "key", "k": "KeyA", "d": true}`: `k` is the browser's `KeyboardEvent.code`, `d` = pressed
- `{"t": "text", "s": "…"}`: typed text
- `{"t": "cad"}`: Ctrl+Alt+Del

## Direct link

The teacher's program or page and the pupil's computer talk over a WebRTC data channel named `pc` (ordered,
reliable, DTLS-encrypted). No STUN or TURN: each side gives the addresses of its own network cards, so the link opens
inside one network, across subnets the school's routers route, and where one side is behind the other's NAT. The
installer allows incoming UDP to the program from private addresses (firewall rule «Олимп Класс»).

1. The viewer makes an offer (no trickle: it waits up to 1.5 s for its addresses) and sends it:
   `POST /pc/<id>/rtc {"sdp": "…", "kind": "live" | "thumb"}` → `{"id": "9f2c…"}`. At most 4 waiting offers a
   computer (`429`), each lives 30 s; a waiting offer makes the computer poll every 2 s.
2. The computer gets it in `rtc` of the poll answer and answers: `POST /pc/api/rtc {"id": "9f2c…", "sdp": "…"}`, or
   `{"id": "9f2c…", "error": "busy"}` (more than 6 links) → `204`.
3. The viewer asks `GET /pc/<id>/rtc?id=9f2c…` every 300 ms: `204` waiting, `{"sdp": "…"}`, `{"error": "…"}`,
   `404` gone. No channel within 6 s after the answer: the viewer uses the site (Live control, Small screenshot).
4. While it shows the screen over the link, the viewer says so every 15 s: `POST /pc/<id>/rtc {"alive": true}`
   (who watches is shown on the tiles).

Messages on the channel. Text is JSON with `t`; binary starts with a type byte.

- computer → viewer: `{"t": "hello", "w": 1920, "h": 1080, "v": 2}` when the channel opens;
  `[1][uint16 w][uint16 h][tile records]` screen tiles (whole tiles, under 200 KB a message);
  `[2][JPEG]` a small screenshot.
- viewer → computer: `{"t": "live", "on": true, "fps": 15}`, `{"t": "key"}` (send the whole screen),
  `{"t": "thumb", "interval": 3}` (`0` = stop), `{"t": "input", "events": […]}` (the events of Live control),
  `{"t": "ping"}` every 10 s, `{"t": "bye"}`. Nothing heard for 60 s: the computer closes the link.

Files, both ways, one at a time: `{"t": "file", "name": "Папка/a.txt", "size": 123, "to": "drop" | "clip"}` then
`[3][bytes]` pieces of up to 64 KB then `{"t": "file-end"}` (or `{"t": "file-cancel"}`); the other side answers
`{"t": "file-ok", "name": "…"}` or `{"t": "file-error", "error": "size" | "name"}`. `{"t": "mkdir", "name":
"Папка/пустая", "to": …}` makes an empty folder. Names are relative with `/`; `..`, drive letters and bad characters
are dropped, so nothing lands outside the target folder. A top-level name that already exists gets « (2)». Without
`to`, the file goes to «От учителя» (no limit over the link; the site keeps its 50 MB).

- Dropped on the screen: viewer `{"t": "drop", "x": 812, "y": 400}` (screen pixels) → computer `{"t": "drop-ready",
  "dir": "Документы"}`: the folder of the Explorer window under that point, the desktop, otherwise «От учителя».
  Then the files with `"to": "drop"` and `{"t": "drop-end"}` → `{"t": "drop-done", "files": 3, "dir": "Документы"}`.
  Through the site (no direct link) dropped files go to «От учителя», folders packed into a zip.
- Clipboard, while the teacher controls the screen. Viewer → computer: `{"t": "clip", "text": "…"}`, `[4][PNG]`, or
  files: `{"t": "clip-start"}`, files with `"to": "clip"`, `{"t": "clip-files"}`; the computer keeps them in
  `C:\Users\Public\Documents\Олимп Класс\Буфер обмена` (emptied on the next copy) and puts them in the clipboard.
  Viewer `{"t": "clip-sync", "on": true}` asks for the pupil's copies: the same messages come back, or
  `{"t": "clip-big", "size": 734003200}` for files over 500 MB (drag them instead). Pictures up to 16 MB. Through
  the site only text.

Quality: over the link up to 15 frames a second at JPEG quality 70; through the site up to 5 at 45. A small
screenshot is sent only when the picture changed (otherwise once in 30 s through the site). Every viewer keeps its
own last frame on the pupil's side, so the site and direct viewers do not take changes from each other. Files over
the link have no 50 MB limit and do not touch the site.

## Teacher's program

The teacher's window calls the same pages as «Мои компьютеры» below with `Authorization: Teacher <key>` instead of
the session (no CSRF for these calls). Signing in goes through the browser, the program never sees a password:

- `POST /pc/app/login {"name": "NOTEBOOK"}` → `{"code": "ABCD-EFGH", "secret": "…", "url": "https://…/pc/app/allow/ABCD-EFGH",
  "interval": 2, "expires": 600}`. The program opens `url`; the teacher, signed in on the site, presses «Разрешить».
- `POST /pc/app/token {"secret": "…"}` → `202 {"wait": true}`, then once `200 {"token", "username", "name"}`;
  `410` when cancelled or expired.
- `GET /pc/app/me` → `{"username", "name", "code", "developer"}`; `POST /pc/app/logout` revokes the key.
- A revoked key, or a teacher without «Управление компьютерами», gets `401 {"error": "unauthorized"}`. Keys unused
  for 180 days are removed at night.

## Viewer side (site pages, session cookie or the teacher's key)

- `POST /pc/watch` every 10 s while «Мои компьютеры» is open: computers of that teacher poll every 2 s and send small
  screenshots every 3 s. `leave=1` when the page is left or hidden, the program closed or minimized, or another
  group opened: the computers go back to the rare poll (15 s) at their next poll instead of 30 s later.
- `GET /pc/state` also gives `latest` (the newest program) and for each computer `version`, `update` (`""` up to
  date, `"old"` will update itself, `"manual"` the first 1.0.0 that has to be reinstalled) and `update_error`.
- `GET /pc/<id>/frame?since=<seq>` → the tiles changed after `seq` in the same binary format, headers
  `X-Seq`, `X-Screen: <w>x<h>`; `204` when nothing changed.
- `POST /pc/<id>/input` with `{"events": […]}`.
