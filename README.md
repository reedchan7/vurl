# vurl

Grab direct video and photo URLs from X, TikTok, Instagram, YouTube, Facebook, LinkedIn and 1000+ other sites, or download them in one command.

- Videos at the highest available resolution, with audio; photos at full size
- Whole posts in one go: every photo and video of a carousel
- Single-file Python 3.8+ script, standard library only

## Supported platforms

| Platform | Videos | Photos | Needs | Tested with |
| --- | :---: | :---: | --- | --- |
| X / Twitter | ✓ | ✓ original size | – | [photo post](https://x.com/kimokimokimo00/status/2117874487693803712) |
| TikTok | ✓ | ✓ photo posts | – | [FPV mountains](https://www.tiktok.com/@pshepfpv/video/7703603812388343054), [8-photo carousel](https://www.tiktok.com/@tombaenre/photo/7615996667925433632) |
| Instagram | ✓ reels, posts | ✓ incl. carousels | login cookies¹ | [reel](https://www.instagram.com/reel/DfTcDfVTmWH/), [photo](https://www.instagram.com/p/DKuSDC8RWBt/), [mixed carousel](https://www.instagram.com/p/DeuXZADDmxm/) |
| YouTube | ✓ up to 4K | – | yt-dlp, ffmpeg | [Iceland canyon, 4K](https://www.youtube.com/watch?v=kcfs1-ryKWE) |
| Facebook | ✓ | – | yt-dlp, ffmpeg | [Al-Habala waterfall](https://www.facebook.com/alarabiya.english/videos/drone-footage-shows-spectacular-al-habala-waterfall-in-abha-saudi-arabiamp4/636291206949707/) |
| LinkedIn | ✓ | – | yt-dlp | [aerial forest post](https://www.linkedin.com/posts/planta-mi-arbol_les-presentamos-un-nuevo-v%C3%ADdeo-a%C3%A9reo-tomado-activity-7056778925036732416-wypE) |
| [1000+ more sites](https://github.com/yt-dlp/yt-dlp/blob/master/supportedsites.md) (Vimeo, Reddit, Bilibili, …) | ✓ | – | yt-dlp | – |

¹ Add `--cookies-from-browser chrome` (or `brave`, `firefox`, `safari`, `edge`) while logged in to Instagram in that browser, or set `VURL_COOKIES_FROM_BROWSER=chrome` once. Reading cookies uses yt-dlp.

[yt-dlp](https://github.com/yt-dlp/yt-dlp) and [ffmpeg](https://ffmpeg.org) are optional: X and TikTok work without them. Sites that serve video and audio separately (YouTube, Facebook) need ffmpeg to merge them. Animated GIFs (such as X/Twitter GIFs served as MP4) are automatically converted to `.gif` when ffmpeg is available; pass `--no-gif` to keep the original MP4. Keep yt-dlp current (`brew upgrade yt-dlp` or `yt-dlp -U`); outdated versions get `HTTP 403` from YouTube.

## Install

```sh
curl -fsSL https://raw.githubusercontent.com/reedchan7/vurl/main/install.sh | sh
```

Installs the latest release (SHA-256 verified) to `/usr/local/bin` if writable, otherwise `~/.local/bin`. Rerun to upgrade; an existing `vurl` on `PATH` is replaced in place.

```sh
curl -fsSL https://raw.githubusercontent.com/reedchan7/vurl/main/install.sh | VURL_VERSION=1.1.0 sh        # pin a version
curl -fsSL https://raw.githubusercontent.com/reedchan7/vurl/main/install.sh | VURL_INSTALL_DIR=~/bin sh   # custom dir
```

Or grab the single file from the release directly:

```sh
curl -fsSL -o /usr/local/bin/vurl https://github.com/reedchan7/vurl/releases/latest/download/vurl
chmod +x /usr/local/bin/vurl
```

Uninstall: `rm "$(command -v vurl)"`

## Usage

List direct URLs (no download):

```console
$ vurl https://x.com/kimokimokimo00/status/2117874487693803712
Photo 1  1320x2196  174.4 KB
https://pbs.twimg.com/media/HWNHK7_b0AAiR2N.jpg?name=orig
...

$ vurl 'https://www.youtube.com/watch?v=kcfs1-ryKWE'
3840x2160  1:07  104.0 MB  separate audio (merged by -d)
https://rr1---sn-....googlevideo.com/videoplayback?...itag=401...
Audio  https://rr1---sn-....googlevideo.com/videoplayback?...itag=140...
```

Download with `-d` (current directory) or `-o DIR`:

```console
$ vurl -o ~/Downloads 'https://www.youtube.com/watch?v=kcfs1-ryKWE'
  vurl  youtube.com · 1 video

  ✓ youtube-kcfs1-ryKWE.mp4   3840×2160   105.1 MB

  Saved 1 file · 105.1 MB · 38.3s → ~/Downloads

$ vurl -d --cookies-from-browser brave https://www.instagram.com/p/DeuXZADDmxm/
  vurl  instagram.com/beautifuldestinations · 1 video · 6 photos

  ✓ instagram-DeuXZADDmxm-1.mp4   720×960     514.3 KB
  ✓ instagram-DeuXZADDmxm-2.jpg   1080×1440   419.7 KB
  ...
  ✓ instagram-DeuXZADDmxm-7.jpg   1080×1440   286.5 KB

  Saved 7 files · 3.1 MB · 14.9s → ~/Downloads
```

More:

```sh
vurl 2117874487693803712                                  # bare X status ID
vurl -d https://vm.tiktok.com/...                         # TikTok short links
vurl --json URL | jq -r '.photos[].url'                   # JSON for scripts
vurl -d URL | xargs open                                  # piped: one saved path per line
vurl -v URL                                               # extraction log and every quality variant
```

| Flag | |
| --- | --- |
| `-d`, `--download` | Download into the current directory |
| `-o`, `--output-dir DIR` | Download into `DIR` |
| `--no-gif` | Keep animated GIFs (e.g. X/Twitter GIFs) as `.mp4` instead of converting to `.gif` |
| `--cookies-from-browser BROWSER` | Use your browser's login cookies (required for Instagram) |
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
