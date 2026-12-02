#!/usr/bin/env python3
"""PreToolUse フック: Claude による push（公開操作）を止める。

push は人が自分のターミナルで行う方針のため、Bash で実行されるコマンドに
git push などが含まれていたら終了コード 2 で実行を止める。
"""

import json
import re
import sys

BLOCKED_PATTERNS = [
    # git push / git -C dir push / git --git-dir=... push など
    (r"\bgit\b(\s+-\S+(\s+\S+)?)*\s+push\b", "git push"),
    # gh 経由でリモートに反映される操作
    (r"\bgh\s+repo\s+sync\b", "gh repo sync"),
    (r"\bgh\s+pr\s+(create|merge)\b", "gh pr create / merge"),
    (r"\bgh\s+release\s+create\b", "gh release create"),
]


def main() -> int:
    try:
        payload = json.load(sys.stdin)
    except json.JSONDecodeError:
        return 0

    if payload.get("tool_name") != "Bash":
        return 0

    command = payload.get("tool_input", {}).get("command", "")
    for pattern, label in BLOCKED_PATTERNS:
        if re.search(pattern, command):
            print(
                f"[block_push] {label} はこのプロジェクトでは禁止です。"
                "push と公開は本人がターミナルで行います。"
                "コミットまでで止めて、push するコマンドをユーザーに伝えてください。",
                file=sys.stderr,
            )
            return 2
    return 0


if __name__ == "__main__":
    sys.exit(main())
