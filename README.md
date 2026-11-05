# vurl

Grab direct video and photo URLs from X/Twitter, TikTok, and any site yt-dlp supports, or download them in one go.

- Videos at the highest available resolution, photos at original size
- Single-file Python 3.8+ script, standard library only
- Optional: `yt-dlp` (fallback for other sites), `ffmpeg` (HLS / m3u8 streams)

## Install

```sh
curl -fsSL https://raw.githubusercontent.com/reedchan7/vurl/main/install.sh | sh
```

Installs the latest release (SHA-256 verified) to `/usr/local/bin` if writable, otherwise `~/.local/bin`. Rerun to upgrade; an existing `vurl` on `PATH` is replaced in place.

```sh
curl -fsSL https://raw.githubusercontent.com/reedchan7/vurl/main/install.sh | VURL_VERSION=1.0.0 sh        # pin a version
curl -fsSL https://raw.githubusercontent.com/reedchan7/vurl/main/install.sh | VURL_INSTALL_DIR=~/bin sh   # custom dir
```

Or grab the single file from the release directly:

```sh
curl -fsSL -o /usr/local/bin/vurl https://github.com/reedchan7/vurl/releases/latest/download/vurl
chmod +x /usr/local/bin/vurl
```

Uninstall: `rm "$(command -v vurl)"`

## Usage

List direct URLs:

```console
$ vurl https://x.com/kimokimokimo00/status/2117874487693803712
Photo 1  1320x2196  174.4 KB
https://pbs.twimg.com/media/HWNHK7_b0AAiR2N.jpg?name=orig

Photo 2  1320x2188  167.5 KB
https://pbs.twimg.com/media/HWNHK8BbIAANjy9.jpg?name=orig
...
```

Download everything (`-d`), or into a directory (`-o` implies `-d`):

```console
$ vurl -o ~/Downloads https://x.com/kimokimokimo00/status/2117874487693803712
  vurl  x.com/kimokimokimo00 · 4 photos

  ✓ x-2117874487693803712-1.jpg   1320×2196   174.4 KB
  ✓ x-2117874487693803712-2.jpg   1320×2188   167.5 KB
  ✓ x-2117874487693803712-3.jpg   1320×2199   173.8 KB
  ✓ x-2117874487693803712-4.jpg   1320×2198   157.3 KB

  Saved 4 files · 673.0 KB · 1.2s → ~/Downloads
```

More:

```sh
vurl 2117874487693803712                              # bare X status ID
vurl -d 'https://www.tiktok.com/@user/video/7...'     # TikTok, short links (vm.tiktok.com) work too
vurl --json 2117874487693803712 | jq -r '.photos[].url'
vurl -d URL | xargs open                              # piped: prints one saved path per line
vurl -v URL                                           # show extraction steps and every quality variant
```

| Flag | |
| --- | --- |
| `-d`, `--download` | Download into the current directory |
| `-o`, `--output-dir DIR` | Download into `DIR` |
| `--json` | JSON output (adds `files` when downloading) |
| `-v`, `--verbose` | Extraction log and all variants |
| `--no-check` | Skip HEAD probes for size |
| `-V`, `--version` | Print version |

Files are named `{platform}-{id}.{ext}`, or `{platform}-{id}-N.{ext}` when a post has several items (videos first, then photos). Set `NO_COLOR=1` to disable colors.

## Test

```sh
python3 test_vurl.py
```

## License

[MIT](LICENSE)
