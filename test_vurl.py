#!/usr/bin/env python3
from __future__ import annotations

import http.server
import importlib.machinery
import importlib.util
import io
import json
import os
import tempfile
import threading
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent
loader = importlib.machinery.SourceFileLoader("vurl", str(ROOT / "vurl"))
spec = importlib.util.spec_from_loader("vurl", loader)
assert spec is not None
vurl = importlib.util.module_from_spec(spec)
loader.exec_module(vurl)


class FilenameTests(unittest.TestCase):
    def test_single_video(self) -> None:
        name = vurl.output_filename({"platform": "x", "id": "123"}, index=1, total=1, ext="mp4")
        self.assertEqual(name, "x-123.mp4")

    def test_multiple_videos_are_numbered(self) -> None:
        name = vurl.output_filename({"platform": "tiktok", "id": "999"}, index=2, total=2, ext="mp4")
        self.assertEqual(name, "tiktok-999-2.mp4")

    def test_sanitizes_id(self) -> None:
        name = vurl.output_filename({"platform": "generic", "id": "a/b c"}, index=1, total=1, ext="mp4")
        self.assertEqual(name, "generic-a_b_c.mp4")


class HelpTests(unittest.TestCase):
    def test_help_lists_examples_and_download_flags(self) -> None:
        text = vurl.build_parser(prog="vurl").format_help()
        self.assertIn("examples:", text)
        self.assertIn("vurl -d", text)
        self.assertIn("-d, --download", text)
        self.assertIn("vurl -o ~/Movies", text)
        self.assertIn("--output-dir", text)
        self.assertIn("{platform}-{id}.mp4", text)
        self.assertIn("-o takes a directory", text)


class VersionTests(unittest.TestCase):
    def test_version_flag(self) -> None:
        buf = io.StringIO()
        with mock.patch("sys.stdout", buf), self.assertRaises(SystemExit) as ctx:
            vurl.build_parser(prog="vurl").parse_args(["--version"])
        self.assertEqual(ctx.exception.code, 0)
        self.assertEqual(buf.getvalue().strip(), f"vurl {vurl.__version__}")


class ParseArgsTests(unittest.TestCase):
    def test_download_flag(self) -> None:
        args = vurl.parse_args(["--download", "https://x.com/i/status/1"])
        self.assertTrue(args.download)
        self.assertIsNone(args.output_dir)

    def test_download_short_flag(self) -> None:
        args = vurl.parse_args(["-d", "https://x.com/i/status/1"])
        self.assertTrue(args.download)

    def test_output_dir_short_flag(self) -> None:
        args = vurl.parse_args(["-o", "/tmp/videos", "https://x.com/i/status/1"])
        self.assertEqual(args.output_dir, "/tmp/videos")

    def test_output_dir_long_flag(self) -> None:
        args = vurl.parse_args(["--output-dir", "~/Movies", "https://x.com/i/status/1"])
        self.assertEqual(args.output_dir, "~/Movies")


class OutputDirTests(unittest.TestCase):
    def test_default_is_cwd_when_downloading(self) -> None:
        args = vurl.parse_args(["--download", "https://x.com/i/status/1"])
        self.assertEqual(vurl.resolve_output_dir(args), Path("."))

    def test_output_dir_implies_download(self) -> None:
        args = vurl.parse_args(["-o", "/tmp/videos", "https://x.com/i/status/1"])
        self.assertEqual(vurl.resolve_output_dir(args), Path("/tmp/videos"))

    def test_no_download_returns_none(self) -> None:
        args = vurl.parse_args(["https://x.com/i/status/1"])
        self.assertIsNone(vurl.resolve_output_dir(args))

    def test_expands_user(self) -> None:
        args = vurl.parse_args(["--output-dir", "~/Movies", "https://x.com/i/status/1"])
        self.assertEqual(vurl.resolve_output_dir(args), Path.home() / "Movies")


class LocalServer:
    def __init__(self, body: bytes, content_type: str = "video/mp4") -> None:
        self.body = body
        self.content_type = content_type
        self.requests: list[str] = []
        outer = self

        class Handler(http.server.BaseHTTPRequestHandler):
            def do_GET(self) -> None:
                outer.requests.append(self.path)
                self.send_response(200)
                self.send_header("Content-Type", outer.content_type)
                self.send_header("Content-Length", str(len(outer.body)))
                self.end_headers()
                self.wfile.write(outer.body)

            def log_message(self, *_args: object) -> None:
                pass

        self.server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        self.thread.start()

    @property
    def url(self) -> str:
        host, port = self.server.server_address[:2]
        return f"http://{host}:{port}/video.mp4"

    def close(self) -> None:
        self.server.shutdown()
        self.server.server_close()


class DownloadHttpTests(unittest.TestCase):
    def test_writes_body_to_dest(self) -> None:
        server = LocalServer(b"fake-mp4-bytes")
        self.addCleanup(server.close)
        dest = Path(self.id().replace(".", "_") + ".mp4")
        dest = ROOT / dest.name
        self.addCleanup(lambda: dest.unlink(missing_ok=True))
        dest.unlink(missing_ok=True)
        vurl.download_http(server.url, dest)
        self.assertEqual(dest.read_bytes(), b"fake-mp4-bytes")
        self.assertFalse(Path(str(dest) + ".part").exists())


class DownloadAllTests(unittest.TestCase):
    def test_picks_highest_mp4_variant(self) -> None:
        info = {
            "platform": "x",
            "id": "42",
            "videos": [
                {
                    "url": "http://cdn/720.mp4",
                    "width": 1280,
                    "height": 720,
                    "variants": [
                        {"url": "http://cdn/480.mp4", "width": 854, "height": 480, "bitrate": 1000, "container": "mp4"},
                        {"url": "http://cdn/1080.mp4", "width": 1920, "height": 1080, "bitrate": 4000, "container": "mp4"},
                        {"url": "http://cdn/720.mp4", "width": 1280, "height": 720, "bitrate": 2000, "container": "mp4"},
                        {"url": "http://cdn/master.m3u8", "width": 1920, "height": 1080, "container": "m3u8"},
                    ],
                }
            ],
        }
        calls: list[tuple[str, Path, str | None]] = []

        def fake_download_one(url: str, dest: Path, *, container: str | None, **_kw: object) -> None:
            dest.write_bytes(b"ok")
            calls.append((url, dest, container))

        with mock.patch.object(vurl, "download_one", side_effect=fake_download_one):
            saved = vurl.download_all(info, ROOT)
        self.addCleanup(lambda: (ROOT / "x-42.mp4").unlink(missing_ok=True))
        self.assertEqual([c[0] for c in calls], ["http://cdn/1080.mp4"])
        self.assertEqual(saved, [ROOT / "x-42.mp4"])
        self.assertEqual(calls[0][2], "mp4")

    def test_higher_hls_beats_lower_mp4(self) -> None:
        info = {
            "platform": "x",
            "id": "43",
            "videos": [
                {
                    "url": "http://cdn/720.mp4",
                    "variants": [
                        {"url": "http://cdn/720.mp4", "height": 720, "bitrate": 2000, "container": "mp4"},
                        {"url": "http://cdn/1080.m3u8", "height": 1080, "container": "m3u8"},
                    ],
                }
            ],
        }
        calls: list[tuple[str, Path, str | None]] = []

        def fake_download_one(url: str, dest: Path, *, container: str | None, **_kw: object) -> None:
            dest.write_bytes(b"ok")
            calls.append((url, dest, container))

        with mock.patch.object(vurl, "download_one", side_effect=fake_download_one):
            vurl.download_all(info, ROOT)
        self.addCleanup(lambda: (ROOT / "x-43.mp4").unlink(missing_ok=True))
        self.assertEqual(calls[0][0], "http://cdn/1080.m3u8")
        self.assertEqual(calls[0][2], "m3u8")


class PhotoTests(unittest.TestCase):
    def test_fx_photos_use_orig(self) -> None:
        payload = {
            "tweet": {
                "id": "5",
                "media": {
                    "all": [
                        {"type": "photo", "id": "p1", "url": "https://pbs.twimg.com/media/A.jpg?name=small", "width": 10, "height": 20},
                        {"type": "photo", "id": "p2", "url": "https://pbs.twimg.com/media/B.png", "width": 30, "height": 40},
                    ]
                },
            }
        }
        info = vurl.normalize_fx(payload)
        self.assertEqual(info["videos"], [])
        self.assertEqual(
            [p["url"] for p in info["photos"]],
            ["https://pbs.twimg.com/media/A.jpg?name=orig", "https://pbs.twimg.com/media/B.png?name=orig"],
        )
        self.assertEqual((info["photos"][0]["width"], info["photos"][0]["height"]), (10, 20))

    def test_vx_photos(self) -> None:
        payload = {
            "tweetID": "6",
            "media_extended": [
                {"type": "image", "id_str": "p1", "url": "https://pbs.twimg.com/media/C.jpg", "size": {"width": 1, "height": 2}}
            ],
        }
        info = vurl.normalize_vx(payload)
        self.assertEqual(info["photos"][0]["url"], "https://pbs.twimg.com/media/C.jpg?name=orig")
        self.assertEqual(info["photos"][0]["height"], 2)

    def test_photo_ext(self) -> None:
        self.assertEqual(vurl.photo_ext("https://pbs.twimg.com/media/A.png?name=orig"), "png")
        self.assertEqual(vurl.photo_ext("https://pbs.twimg.com/media/A?format=webp&name=orig"), "webp")
        self.assertEqual(vurl.photo_ext("https://example.com/a"), "jpg")

    def test_download_all_numbers_videos_then_photos(self) -> None:
        info = {
            "platform": "x",
            "id": "77",
            "videos": [{"url": "http://cdn/v.mp4", "variants": [{"url": "http://cdn/v.mp4", "height": 720, "container": "mp4"}]}],
            "photos": [
                {"url": "https://pbs.twimg.com/media/A.jpg?name=orig"},
                {"url": "https://pbs.twimg.com/media/B.png?name=orig"},
            ],
        }
        calls: list[tuple[str, str]] = []

        def fake_download_one(url: str, dest: Path, *, container: str | None, **_kw: object) -> None:
            calls.append((url, dest.name))

        with mock.patch.object(vurl, "download_one", side_effect=fake_download_one):
            saved = vurl.download_all(info, ROOT)
        self.assertEqual([c[1] for c in calls], ["x-77-1.mp4", "x-77-2.jpg", "x-77-3.png"])
        self.assertEqual(len(saved), 3)

    def test_photo_only_single_has_no_index(self) -> None:
        info = {"platform": "x", "id": "78", "videos": [], "photos": [{"url": "https://pbs.twimg.com/media/A.jpg?name=orig"}]}
        names: list[str] = []
        with mock.patch.object(vurl, "download_one", side_effect=lambda url, dest, **_kw: names.append(dest.name)):
            vurl.download_all(info, ROOT)
        self.assertEqual(names, ["x-78.jpg"])


class ProgressTests(unittest.TestCase):
    def render(self, fn) -> str:
        buf = io.StringIO()
        progress = vurl.Progress(buf, enabled=True)
        progress.color = False
        with mock.patch.object(vurl.shutil, "get_terminal_size", return_value=os.terminal_size((100, 24))):
            fn(progress)
        return buf.getvalue()

    def test_disabled_writes_nothing(self) -> None:
        buf = io.StringIO()
        progress = vurl.Progress(buf)
        progress.header("x.com/a", "1 photo", ["a.jpg"])
        progress.start("a.jpg")
        progress.update(10, 20, force=True)
        progress.done("1×1", 20)
        progress.summary(1, 20, 0.5, ROOT)
        self.assertEqual(buf.getvalue(), "")

    def test_full_flow(self) -> None:
        def flow(p) -> None:
            p.header("x.com/kimo", "4 photos", ["x-1-1.jpg", "x-1-2.jpg"])
            p.start("x-1-1.jpg")
            p.update(512, 1024, force=True)
            p.done("1320×2196", 178579)
            p.summary(1, 178579, 1.23, Path.home() / "Downloads")

        out = self.render(flow)
        self.assertIn("vurl  x.com/kimo · 4 photos", out)
        self.assertIn(" 50%", out)
        self.assertIn("━", out)
        self.assertIn("\r\x1b[2K  ✓ x-1-1.jpg   1320×2196   174.4 KB\n", out)
        self.assertIn("Saved 1 file · 174.4 KB · 1.2s → ~/Downloads", out)
        self.assertNotIn("\x1b[3", out)

    def test_lines_fit_terminal(self) -> None:
        def flow(p) -> None:
            p.header("x.com/a", "1 video", ["v" * 200 + ".mp4"])
            p.start("v" * 200 + ".mp4")
            p.update(10_000_000, 20_000_000, force=True)

        out = self.render(flow)
        live = out.split("\r\x1b[2K")[-1]
        self.assertLessEqual(len(live), 99)
        self.assertIn("…", live)

    def test_labels(self) -> None:
        self.assertEqual(vurl.count_label(1, 4), "1 video · 4 photos")
        self.assertEqual(vurl.count_label(0, 1), "1 photo")
        self.assertEqual(vurl.count_label(0, 0, 1), "1 gif")
        self.assertEqual(vurl.count_label(1, 2, 2), "1 video · 2 gifs · 2 photos")
        self.assertEqual(vurl.media_label({"platform": "x", "author": {"screen_name": "kimo"}}), "x.com/kimo")


class GifTests(unittest.TestCase):
    def test_is_gif_by_type_and_tweet_video_url(self) -> None:
        self.assertTrue(vurl.is_gif({"type": "gif", "url": "https://cdn/a.mp4"}))
        self.assertTrue(vurl.is_gif({"type": "animated_gif", "url": "https://cdn/a.mp4"}))
        self.assertTrue(vurl.is_gif({"type": "video", "url": "https://video.twimg.com/tweet_video/Abc.mp4"}))
        self.assertFalse(vurl.is_gif({"type": "video", "url": "https://video.twimg.com/ext_tw_video/1/pu/vid/a.mp4"}))

    def test_print_video_formats_gif_without_zero_duration(self) -> None:
        item = {
            "type": "gif",
            "duration": 0,
            "width": 252,
            "height": 450,
            "url": "https://video.twimg.com/tweet_video/Abc.mp4",
            "head": {"bytes": 421471, "status": 200},
            "variants": [],
        }
        buf = io.StringIO()
        with mock.patch("sys.stdout", buf):
            vurl.print_video(item, None, False)
        out = buf.getvalue()
        self.assertIn("GIF  252x450  411.6 KB", out)
        self.assertNotIn("0:00", out)

    def test_download_all_converts_gif_with_ffmpeg(self) -> None:
        info = {
            "platform": "x",
            "id": "555",
            "videos": [
                {
                    "type": "gif",
                    "duration": 0,
                    "width": 252,
                    "height": 450,
                    "url": "https://video.twimg.com/tweet_video/Abc.mp4",
                    "variants": [{"url": "https://video.twimg.com/tweet_video/Abc.mp4", "container": "mp4"}],
                }
            ],
            "photos": [{"url": "https://pbs.twimg.com/media/P.jpg?name=orig"}],
        }
        downloaded: list[Path] = []
        converted: list[tuple[Path, Path]] = []

        def fake_download_one(url: str, dest: Path, **_kw: object) -> Path:
            dest.write_bytes(b"mp4")
            downloaded.append(dest)
            return dest

        def fake_convert(src: Path, dest: Path) -> None:
            converted.append((src, dest))
            dest.write_bytes(b"GIF89a")

        with tempfile.TemporaryDirectory() as tmp, mock.patch.object(
            vurl, "which", return_value="/usr/bin/ffmpeg"
        ), mock.patch.object(vurl, "download_one", side_effect=fake_download_one), mock.patch.object(
            vurl, "convert_mp4_to_gif", side_effect=fake_convert
        ):
            saved = vurl.download_all(info, Path(tmp))
            self.assertEqual([p.name for p in saved], ["x-555-1.gif", "x-555-2.jpg"])
            self.assertEqual(len(converted), 1)
            self.assertEqual(converted[0][1].name, "x-555-1.gif")
            self.assertEqual(converted[0][0].suffix, ".mp4")
            self.assertFalse(converted[0][0].exists())
            self.assertEqual((Path(tmp) / "x-555-1.gif").read_bytes(), b"GIF89a")

    def test_download_all_no_gif_keeps_mp4(self) -> None:
        info = {
            "platform": "x",
            "id": "556",
            "videos": [
                {
                    "type": "gif",
                    "duration": 0,
                    "url": "https://video.twimg.com/tweet_video/Abc.mp4",
                    "variants": [{"url": "https://video.twimg.com/tweet_video/Abc.mp4", "container": "mp4"}],
                }
            ],
        }
        def fake_dl(url: str, dest: Path, **_kw: object) -> Path:
            dest.write_bytes(b"mp4")
            return dest

        with tempfile.TemporaryDirectory() as tmp, mock.patch.object(
            vurl, "download_one", side_effect=fake_dl
        ), mock.patch.object(vurl, "convert_mp4_to_gif") as conv:
            saved = vurl.download_all(info, Path(tmp), convert_gifs=False)
            self.assertEqual([p.name for p in saved], ["x-556.mp4"])
            conv.assert_not_called()

    def test_download_all_without_ffmpeg_falls_back_to_mp4(self) -> None:
        info = {
            "platform": "x",
            "id": "557",
            "videos": [
                {
                    "type": "gif",
                    "duration": 0,
                    "url": "https://video.twimg.com/tweet_video/Abc.mp4",
                    "variants": [{"url": "https://video.twimg.com/tweet_video/Abc.mp4", "container": "mp4"}],
                }
            ],
        }
        def fake_dl(url: str, dest: Path, **_kw: object) -> Path:
            dest.write_bytes(b"mp4")
            return dest

        err = io.StringIO()
        with tempfile.TemporaryDirectory() as tmp, mock.patch.object(
            vurl, "which", return_value=None
        ), mock.patch.object(vurl, "download_one", side_effect=fake_dl), mock.patch("sys.stderr", err):
            saved = vurl.download_all(info, Path(tmp))
            self.assertEqual([p.name for p in saved], ["x-557.mp4"])
            self.assertIn("ffmpeg not found", err.getvalue())

    def test_download_all_direct_gif_url_skips_ffmpeg(self) -> None:
        info = {
            "platform": "generic",
            "id": "558",
            "videos": [
                {
                    "type": "gif",
                    "url": "https://cdn.example.com/cat.gif",
                    "variants": [{"url": "https://cdn.example.com/cat.gif", "container": None}],
                }
            ],
        }
        def fake_dl(url: str, dest: Path, **_kw: object) -> Path:
            dest.write_bytes(b"GIF89a")
            return dest

        with tempfile.TemporaryDirectory() as tmp, mock.patch.object(
            vurl, "download_one", side_effect=fake_dl
        ), mock.patch.object(vurl, "convert_mp4_to_gif") as conv:
            saved = vurl.download_all(info, Path(tmp))
            self.assertEqual([p.name for p in saved], ["generic-558.gif"])
            conv.assert_not_called()

    def test_no_gif_flag_passed_to_download_all(self) -> None:
        info = {
            "platform": "x",
            "id": "559",
            "source": "test",
            "videos": [{"type": "gif", "url": "https://video.twimg.com/tweet_video/Abc.mp4", "variants": []}],
        }
        with tempfile.TemporaryDirectory() as tmp, mock.patch.object(
            vurl, "fetch", return_value=info
        ), mock.patch.object(vurl, "download_all", return_value=[]) as dl, mock.patch("sys.stdout", io.StringIO()):
            vurl.main(["--no-gif", "-o", tmp, "https://x.com/i/status/559"])
            self.assertFalse(dl.call_args.kwargs["convert_gifs"])


class DetectTests(unittest.TestCase):
    def test_instagram_urls(self) -> None:
        for url in (
            "https://www.instagram.com/p/DKuSDC8RWBt/",
            "https://www.instagram.com/reel/DKuSDC8RWBt/?igsh=x",
            "https://www.instagram.com/drone.globe/p/DKuSDC8RWBt/",
            "instagram.com/reels/DKuSDC8RWBt",
        ):
            self.assertEqual(vurl.detect(url)[:2], ("instagram", "DKuSDC8RWBt"), url)

    def test_tiktok_photo_url(self) -> None:
        platform, ident, page = vurl.detect("https://www.tiktok.com/@tombaenre/photo/7615996667925433632")
        self.assertEqual((platform, ident), ("tiktok", "7615996667925433632"))
        self.assertIn("/photo/", page)

    def test_other_sites_are_generic(self) -> None:
        self.assertEqual(vurl.detect("https://www.youtube.com/watch?v=kcfs1-ryKWE")[0], "generic")

    def test_instagram_media_id(self) -> None:
        self.assertEqual(vurl.instagram_media_id("DfTcDfVTmWH"), 4022682277276181895)


class InstagramTests(unittest.TestCase):
    def test_carousel_with_video_and_photo(self) -> None:
        post = {
            "user": {"username": "beautifuldestinations", "full_name": "BD"},
            "carousel_media": [
                {
                    "pk": "1",
                    "video_duration": 5.5,
                    "original_width": 720,
                    "original_height": 960,
                    "video_versions": [
                        {"url": "https://cdn/v720.mp4", "width": 720, "height": 960},
                        {"url": "https://cdn/v720.mp4", "width": 720, "height": 960},
                        {"url": "https://cdn/v480.mp4", "width": 480, "height": 640},
                    ],
                    "image_versions2": {"candidates": [{"url": "https://cdn/cover.jpg", "width": 720, "height": 960}]},
                },
                {
                    "pk": "2",
                    "image_versions2": {
                        "candidates": [
                            {"url": "https://cdn/small.jpg", "width": 360, "height": 480},
                            {"url": "https://cdn/big.jpg", "width": 1080, "height": 1440},
                        ]
                    },
                },
            ],
        }
        info = vurl.normalize_instagram(post, "DeuXZADDmxm", "https://www.instagram.com/p/DeuXZADDmxm/")
        self.assertEqual(info["platform"], "instagram")
        self.assertEqual(info["author"]["screen_name"], "beautifuldestinations")
        self.assertEqual(len(info["videos"]), 1)
        self.assertEqual(info["videos"][0]["url"], "https://cdn/v720.mp4")
        self.assertEqual(len(info["videos"][0]["variants"]), 2)
        self.assertEqual([(p["url"], p["width"]) for p in info["photos"]], [("https://cdn/big.jpg", 1080)])


class TikTokPhotoTests(unittest.TestCase):
    def test_tikwm_images_become_photos(self) -> None:
        payload = {
            "code": 0,
            "data": {
                "id": "761",
                "images": ["https://p16/a.jpeg", "https://p16/b.jpeg"],
                "play": "https://music/x.mp3",
                "author": {"nickname": "Tom", "unique_id": "tombaenre"},
            },
        }
        with mock.patch.object(vurl, "http_json", return_value=payload):
            info = vurl.fetch_tiktok_tikwm("https://www.tiktok.com/@tombaenre/photo/761", "761")
        self.assertEqual(info["videos"], [])
        self.assertEqual([p["url"] for p in info["photos"]], ["https://p16/a.jpeg", "https://p16/b.jpeg"])
        self.assertEqual(info["author"]["screen_name"], "tombaenre")


class YtdlpTests(unittest.TestCase):
    ENTRY = {
        "id": "kcfs1-ryKWE",
        "extractor": "youtube",
        "webpage_url": "https://www.youtube.com/watch?v=kcfs1-ryKWE",
        "duration": 67,
        "format_id": "401+140",
        "width": 3840,
        "height": 2160,
        "formats": [
            {"format_id": "140", "url": "https://gv/a", "ext": "m4a", "vcodec": "none", "acodec": "mp4a.40.2"},
            {"format_id": "18", "url": "https://gv/18", "ext": "mp4", "vcodec": "avc1", "acodec": "mp4a.40.2", "width": 640, "height": 360, "tbr": 461},
            {"format_id": "401", "url": "https://gv/401", "ext": "mp4", "vcodec": "av01", "acodec": "none", "width": 3840, "height": 2160, "tbr": 12990},
        ],
        "requested_formats": [
            {"format_id": "401", "url": "https://gv/401", "vcodec": "av01", "acodec": "none", "width": 3840, "height": 2160, "filesize": 100},
            {"format_id": "140", "url": "https://gv/a", "vcodec": "none", "acodec": "mp4a.40.2", "filesize_approx": 5},
        ],
    }

    def test_merged_formats(self) -> None:
        info = vurl.normalize_ytdlp([self.ENTRY], platform="generic", item_id="", page_url="https://youtu.be/x")
        self.assertEqual((info["platform"], info["id"]), ("youtube", "kcfs1-ryKWE"))
        video = info["videos"][0]
        self.assertEqual(video["url"], "https://gv/401")
        self.assertEqual(video["audio_url"], "https://gv/a")
        self.assertEqual(video["_ytdlp"], {"url": "https://www.youtube.com/watch?v=kcfs1-ryKWE", "format": "401+140", "index": None, "size": 105})
        flags = {v["url"]: v["video_only"] for v in video["variants"]}
        self.assertEqual(flags, {"https://gv/18": False, "https://gv/401": True})

    def test_json_hides_internal_keys(self) -> None:
        info = vurl.normalize_ytdlp([self.ENTRY], platform="generic", item_id="", page_url="https://youtu.be/x")
        self.assertNotIn("_ytdlp", vurl.json_out(info, False)["videos"][0])

    def test_height_from_url(self) -> None:
        entry = {"id": "1", "extractor": "linkedin", "format_id": "1", "url": "https://dms/mp4-720p-30fp-crf28/0/1", "formats": [{"format_id": "1", "url": "https://dms/mp4-720p-30fp-crf28/0/1", "ext": "mp4"}]}
        video = vurl.normalize_ytdlp_entry(entry)
        self.assertEqual(video["height"], 720)
        self.assertEqual(vurl.fmt_res(None, 720), "720p")

    def test_progress_line(self) -> None:
        self.assertEqual(vurl.parse_ytdlp_progress("vurl 1024 2048 NA 401\n"), (1024, 2048, "401"))
        self.assertEqual(vurl.parse_ytdlp_progress("vurl 10 NA 300.5 140"), (10, 300, "140"))
        self.assertIsNone(vurl.parse_ytdlp_progress("[download] 10%"))

    def test_partial_files(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            stem = Path(tmp) / "youtube-x"
            for name in ("youtube-x.f401.mp4", "youtube-x.f140.m4a.part", "youtube-x.temp.mp4", "youtube-x.mp4"):
                (Path(tmp) / name).write_bytes(b"")
            self.assertEqual(sorted(p.name for p in vurl.ytdlp_files(stem, partial=False)), ["youtube-x.mp4"])
            self.assertEqual(len(vurl.ytdlp_files(stem, partial=True)), 3)

    def test_download_all_routes_to_ytdlp(self) -> None:
        info = vurl.normalize_ytdlp([self.ENTRY], platform="generic", item_id="", page_url="https://youtu.be/x")
        seen = []

        def fake(url: str, dest: Path, **kw: object) -> Path:
            seen.append(kw.get("source"))
            return dest

        with tempfile.TemporaryDirectory() as tmp, mock.patch.object(vurl, "download_one", side_effect=fake):
            saved = vurl.download_all(info, Path(tmp))
        self.assertEqual(saved[0].name, "youtube-kcfs1-ryKWE.mp4")
        self.assertEqual(seen[0]["format"], "401+140")


class MainDownloadTests(unittest.TestCase):
    def test_download_prints_saved_path(self) -> None:
        info = {
            "platform": "x",
            "id": "99",
            "source": "test",
            "videos": [
                {
                    "url": "http://cdn/best.mp4",
                    "width": 1920,
                    "height": 1080,
                    "variants": [
                        {"url": "http://cdn/best.mp4", "width": 1920, "height": 1080, "container": "mp4"},
                    ],
                }
            ],
        }

        def fake_download_one(url: str, dest: Path, *, container: str | None, **_kw: object) -> None:
            dest.parent.mkdir(parents=True, exist_ok=True)
            dest.write_bytes(b"ok")

        buf = io.StringIO()
        with mock.patch.object(vurl, "fetch", return_value=info), mock.patch.object(
            vurl, "download_one", side_effect=fake_download_one
        ), mock.patch("sys.stdout", buf):
            vurl.main(["--download", "-o", str(ROOT), "https://x.com/i/status/99"])
        path = ROOT / "x-99.mp4"
        self.addCleanup(lambda: path.unlink(missing_ok=True))
        self.assertIn(str(path), buf.getvalue())
        self.assertTrue(path.exists())

    def test_json_download_includes_files(self) -> None:
        info = {
            "platform": "tiktok",
            "id": "7",
            "source": "test",
            "videos": [
                {
                    "url": "http://cdn/a.mp4",
                    "variants": [{"url": "http://cdn/a.mp4", "container": "mp4", "height": 1080}],
                }
            ],
        }

        def fake_download_one(url: str, dest: Path, *, container: str | None, **_kw: object) -> None:
            dest.write_bytes(b"ok")

        buf = io.StringIO()
        with mock.patch.object(vurl, "fetch", return_value=info), mock.patch.object(
            vurl, "download_one", side_effect=fake_download_one
        ), mock.patch("sys.stdout", buf):
            vurl.main(["--json", "--download", "-o", str(ROOT), "https://tiktok.com/@a/video/7"])
        path = ROOT / "tiktok-7.mp4"
        self.addCleanup(lambda: path.unlink(missing_ok=True))
        payload = json.loads(buf.getvalue())
        self.assertEqual(payload["files"], [str(path)])


if __name__ == "__main__":
    unittest.main()
