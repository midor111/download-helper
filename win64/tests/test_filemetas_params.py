"""回归：filemetas 的参数形态不能再传错（真实误判过）。

背景（2026-12-10）：
转存成功后从自己网盘取链接失败，当时归因成「31021 = 非会员的下载接口限制」，
于是结论写成「大文件对免费账号就是走不通」，这条错误结论在文档里躺了很久。

真相：`/api/filemetas` 上
  - `target` 要的是**路径数组**，而且必须 POST 放进 body
  - `fsids` 要的才是 **fs_id 数组**，GET query
当时把 fs_id 递给 target 当 GET query 用，服务端拿它当路径查不到文件，
回 31021（官方定义 network error）和 31066（file does not exist），
被误读成权限问题。

这条测试锁两件事：
  1. 送出去的 target 必须是合法 JSON 数组，且内容是路径不是 fs_id
  2. 文件名含特殊字符时必须正确转义（手拼 f'["{path}"]' 会炸）
"""

from __future__ import annotations

import json
import os
import tempfile

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ.setdefault("DLHELPER_HOME", tempfile.mkdtemp(prefix="dlhelper_test_"))

from dlhelper.baidu_transfer import _json_list  # noqa: E402


class TestJsonListEscaping:
    def test_plain_path(self):
        assert _json_list("/a.rar") == '["/a.rar"]'

    def test_quotes_and_backslash(self):
        """文件名带引号/反斜杠时，手拼字符串会产生非法 JSON。"""
        tricky = '/he said "hi"\\x.rar'
        encoded = _json_list(tricky)
        # 必须是合法 JSON，且能原样解码回来
        assert json.loads(encoded) == [tricky], f"转义错乱：{encoded}"

    def test_chinese_name(self):
        encoded = _json_list("/星际争霸.part01.rar")
        assert json.loads(encoded) == ["/星际争霸.part01.rar"]

    def test_newline_and_bracket(self):
        tricky = "/a]b\nc.rar"
        assert json.loads(_json_list(tricky)) == [tricky]


class TestFilemetasParamsArePaths:
    """target 必须是路径数组，不能是裸 fs_id。"""

    def _capture(self, monkeypatch, path):
        from dlhelper import baidu_transfer

        seen: list[dict] = []

        class FakeClient:
            _cookie_header = lambda self: "BDUSS=x"

            def _request(self, method, url, **kwargs):
                seen.append({"method": method, "params": kwargs.get("params"), "data": kwargs.get("data")})
                # 第一次故意不给 dlink，逼它走第二条形态，好把两种都记下来
                if len(seen) == 1:
                    return {"errno": 0, "info": [{"errno": 31021}]}
                return {"errno": 0, "info": [{"dlink": "https://d.pcs.baidu.com/x"}]}

        baidu_transfer.TransferMixin._file_dlink_by_path(
            FakeClient(), path, "BDSTOKEN"
        )
        return seen

    def test_target_is_json_path_array(self, monkeypatch):
        path = "/Stellaris/Stellaris.part01.rar"
        seen = self._capture(monkeypatch, path)
        assert seen, "一次请求都没发出"

        for call in seen:
            target = (call["params"] or {}).get("target") or (call["data"] or {}).get("target")
            assert target is not None, f"没传 target：{call}"
            decoded = json.loads(target)
            assert isinstance(decoded, list), f"target 不是数组：{target}"
            assert decoded == [path], (
                f"target 传的不是路径：{decoded}。传 fs_id 会得到 31021/31066"
            )

    def test_post_form_is_tried_first(self, monkeypatch):
        """POST + body 是主形态（iScript 的写法），应优先尝试。"""
        seen = self._capture(monkeypatch, "/a.rar")
        assert seen[0]["method"] == "POST", (
            f"第一次应用 POST，实际 {seen[0]['method']}。"
            "GET query 塞路径在部分服务端会被忽略"
        )
        assert seen[0]["data"], "POST 形态必须把 target 放在 body 里"

    def test_bdstoken_is_sent(self, monkeypatch):
        seen = self._capture(monkeypatch, "/a.rar")
        for call in seen:
            params = call["params"] or {}
            assert params.get("bdstoken") == "BDSTOKEN", f"没带 bdstoken：{params}"
