"""男女賃金差ランキング：厚生労働省「女性の活躍推進企業データベース」のオープンデータから、
企業が公表した「男女の賃金の差異」（男性を100としたときの女性の賃金）を並べる。"""
import re
from collections import defaultdict
from statistics import median

from lib import oc

PAGE = "https://positive-ryouritsu.mhlw.go.jp/positivedb/opendata/"
TOP = "https://positive-ryouritsu.mhlw.go.jp/positivedb/"


ZIP_URL = PAGE + "download_b.html?w=99"   # 全体版（CSV・UTF-8 BOM付き・ZIP）


def win_download():
    """Python からだと応答が止まるため、Windows の curl.exe / PowerShell で取り直す（ブラウザと同じ手順：ページ→ZIP）。"""
    import os, subprocess, tempfile
    out = oc.RAW / "cache" / "positivedb_all.zip"
    out.parent.mkdir(parents=True, exist_ok=True)
    ua = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) arai-sarai-data opendata (+https://github.com/arai-sarai-data)"
    jar = os.path.join(tempfile.gettempdir(), "positivedb_cookie.txt")
    tries = [
        ["curl.exe", "-sS", "-L", "--max-time", "300", "-A", ua, "-c", jar, "-b", jar, "-o", os.devnull, PAGE],
        ["curl.exe", "-sS", "-L", "--max-time", "900", "-A", ua, "-c", jar, "-b", jar, "-e", PAGE, "-o", str(out), ZIP_URL],
    ]
    try:
        for cmd in tries:
            subprocess.run(cmd, check=True, timeout=1000)
    except Exception as e:
        oc.log("curl.exe failed:", e)
        ps = ("$ProgressPreference='SilentlyContinue';"
              "Invoke-WebRequest -UseBasicParsing -Uri '%s' -SessionVariable s -UserAgent '%s' -TimeoutSec 300 | Out-Null;"
              "Invoke-WebRequest -UseBasicParsing -Uri '%s' -WebSession $s -UserAgent '%s' -Headers @{Referer='%s'} -TimeoutSec 900 -OutFile '%s'"
              % (PAGE, ua, ZIP_URL, ua, PAGE, out))
        try:
            subprocess.run(["powershell", "-NoProfile", "-Command", ps], check=True, timeout=1300)
        except Exception as e2:
            oc.log("PowerShell failed:", e2)
            return None
    if out.exists() and out.stat().st_size > 1_000_000 and out.read_bytes()[:2] == b"PK":
        oc.log("Windows の機能でダウンロードしました", out.stat().st_size)
        return out.read_bytes()
    return None


def load():
    import glob, os
    frames, blobs = [], []
    import time
    cached = oc.RAW / "cache" / "positivedb_all.zip"
    if cached.exists() and time.time() - cached.stat().st_mtime < 7 * 86400 and cached.read_bytes()[:2] == b"PK":
        oc.log("7日以内に取得したZIPを使います")
        blobs.append(cached.read_bytes())
    try:
        if blobs:
            raise StopIteration
        # このサイトは、先にダウンロードページを開いて受け取るクッキー（セッション）が無いと 403 になる
        h = {"Referer": PAGE, "Accept": "text/html,application/xhtml+xml,application/zip,*/*;q=0.8", "Accept-Language": "ja,en;q=0.8",
             "User-Agent": "Mozilla/5.0 (compatible; arai-sarai-data opendata; +https://github.com/arai-sarai-data)"}  # 「bot」を含むUAは403になる
        oc._polite(PAGE)
        oc._session.get(PAGE, headers=h, timeout=60)
        blobs.append(oc.get(ZIP_URL, headers=h, cache="positivedb_all.zip", timeout=120, retries=1))
    except StopIteration:
        pass
    except Exception as e:
        oc.log("direct download failed:", e)
        b = win_download()
        if b:
            blobs.append(b)
    if not blobs:
        local = sorted(glob.glob(os.path.join(os.path.dirname(__file__), "import", "*.zip")))
        oc.check(local, "ダウンロードできませんでした。ブラウザで %s から全体版ZIPを保存し import/ に置いてください" % PAGE)
        blobs.append(open(local[-1], "rb").read())
    for b in blobs:
        for name, data in oc.unzip(b).items():
            if name.lower().endswith(".csv"):
                frames.append(oc.read_csv(data))
    for df in frames:  # 賃金の差異の列を持つ表を使う
        try:
            oc.col(df, "賃金", "差異")
            return df
        except Exception:
            continue
    raise oc.DataError("「男女の賃金の差異」の列を持つ表がありません")


def run():
    df = load()
    c_name = oc.col(df, "企業名")
    c_all = oc.col(df, "賃金", "差異", "全")
    c_reg = oc.col(df, "賃金", "差異", "正規", required=False)
    c_ind = oc.col(df, "業種", required=False)
    c_addr = oc.col(df, "所在地", required=False) or oc.col(df, "都道府県", required=False)
    c_size = oc.col(df, "企業規模", required=False)
    c_no = oc.col(df, "法人番号", required=False)
    rows, seen = [], set()
    for _, r in df.iterrows():
        v = oc.num(r[c_all])
        if v is None or not (5 <= v <= 300):
            continue
        no = str(r[c_no]).strip() if c_no else ""
        if no and no in seen:      # 同じ会社が複数行ある場合は最初の行だけ
            continue
        seen.add(no)
        rows.append({"co": str(r[c_name]).strip(), "gap": v, "reg": oc.num(r[c_reg]) if c_reg else None,
                     "ind": str(r[c_ind]).strip() if c_ind else "", "pref": oc.pref_of_address(str(r[c_addr])) if c_addr else "",
                     "size": str(r[c_size]).strip() if c_size else ""})
    oc.check(len(rows) > 3000, "賃金の差異を公表した企業が少なすぎます(%d)" % len(rows))
    med = median(r["gap"] for r in rows)
    oc.check(40 <= med <= 95, "中央値が想定外です(%.1f)。単位が%%でない可能性" % med)

    cols = [{"key": "co", "label": "企業名"}, {"key": "gap", "label": "女性の賃金（男性=100）", "type": "num", "fmt": "1", "bar": True},
            {"key": "reg", "label": "うち正規雇用", "type": "num", "fmt": "1"}, {"key": "ind", "label": "業種"},
            {"key": "pref", "label": "所在地"}, {"key": "size", "label": "企業規模"}]
    # 1,001人以上の企業で比べる。公表値が20未満・200超は記入の誤りの可能性が高いのでランキングからは除く（検索には残す）
    big = [r for r in rows if r["size"] in ("1001～5000人", "5001人以上") and 20 <= r["gap"] <= 200]
    oc.check(len(big) > 1000, "1,001人以上の企業が少なすぎます(%d)。企業規模の書き方が変わった可能性" % len(big))
    low = sorted(big, key=lambda r: r["gap"])[:300]
    high = sorted(big, key=lambda r: -r["gap"])[:300]
    agg = defaultdict(list)
    for r in rows:
        if r["ind"]:
            agg[r["ind"]].append(r["gap"])
    ind = sorted([{"ind": k, "med": round(median(v), 1), "n": len(v)} for k, v in agg.items() if len(v) >= 20], key=lambda r: r["med"])
    meth = ("女性活躍推進法により、労働者301人以上の企業は「男女の賃金の差異」（男性の平均賃金を100としたときの女性の平均賃金）を公表しています。"
            "その公表値をそのまま並べました。差異は同じ仕事の賃金差ではなく、管理職や正社員の男女比・勤続年数の違いを反映します。"
            "上位・下位は企業規模1,001人以上の企業で比べ、公表値が20未満または200超の企業（記入の誤りの可能性があるもの）は除いています。"
            "同じ企業の行が複数ある場合は1つだけ数えています。")
    R = [{"id": "low", "tab": "差が大きい", "title": "女性の賃金が男性より低い企業（1,001人以上・下位300社）",
          "desc": "男性を100としたときの女性の賃金（全労働者）が低い順。", "rows": low, "columns": cols, "method": meth,
          "trend": oc.trend(low, "ind", 50, "社", "社"), "share_label": "co", "share_value": "gap"},
         {"id": "high", "tab": "差が小さい", "title": "男女の賃金差が小さい企業（1,001人以上・上位300社）",
          "desc": "女性の賃金が男性に近い（または上回る）順。", "rows": high, "columns": cols, "method": meth,
          "trend": oc.trend(high, "ind", 50, "社", "社"), "share_label": "co", "share_value": "gap"},
         {"id": "ind", "tab": "業種別", "title": "業種別の男女賃金差（中央値）",
          "desc": "公表企業が20社以上の業種。数字が小さいほど差が大きい。", "rows": ind, "method": meth,
          "columns": [{"key": "ind", "label": "業種"}, {"key": "med", "label": "女性の賃金（男性=100）の中央値", "type": "num", "fmt": "1", "bar": True},
                      {"key": "n", "label": "企業数", "type": "num"}], "share_label": "ind", "share_value": "med"}]
    meta = {"data_period": "各企業の最新の公表値",
            "stats": [{"label": "公表した企業", "value": len(rows), "unit": "社"},
                      {"label": "女性の賃金（男性=100）の中央値", "value": med, "fmt": "1"},
                      {"label": "男性の7割未満の企業", "value": sum(1 for r in rows if r["gap"] < 70), "unit": "社"}],
            "sources": [{"name": "女性の活躍推進企業データベース（オープンデータ）", "org": "厚生労働省", "url": PAGE, "license": "公共データ利用規約"}]}
    search = [{"n": r["co"], "s": r["pref"] + "・" + r["ind"], "a": r["size"],
               "k": [["女性の賃金（男性=100）", "%.1f" % r["gap"]]] + ([["正規雇用", "%.1f" % r["reg"]]] if r["reg"] else [])} for r in rows]
    oc.write(meta, R, search=search)


if __name__ == "__main__":
    oc.main(run)
