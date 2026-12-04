# core/encoding_repair_v2.py

from __future__ import annotations

import base64
import time
from dataclasses import dataclass
from typing import Literal, Optional, List, Tuple

from pydantic import BaseModel, Field, ValidationError


EncodingMode = Literal["auto", "manual"]


class EncodingRepairRequestV2(BaseModel):
    """
    v2.0 リクエストモデル（Base64 専用）

    - mode: "auto" | "manual"
    - raw_bytes_base64: 元データのバイト列を Base64 文字列化したもの
    - assume_current_encoding: manual 時のみ必須（auto 時は無視してもよい）
    - target_encoding: 出力テキストのエンコーディング（基本 "utf-8"）
    """
    mode: EncodingMode = Field(default="auto")
    # 上限は生バイト 1MiB 相当（Base64 では 4 * ceil(1048576 / 3) 文字）。
    # 製品契約上の入力上限で、超過は検証エラーとして 400 を返す。
    raw_bytes_base64: str = Field(..., min_length=1, max_length=1_398_104)
    assume_current_encoding: Optional[str] = None
    target_encoding: str = "utf-8"


class EncodingRepairResult(BaseModel):
    fixed_text: str
    target_encoding: str = "utf-8"
    changed: bool


class EncodingRepairMeta(BaseModel):
    version: str = "2.0.0"
    mode_used: EncodingMode
    detected_path: Optional[str] = None
    confidence: float
    status: str
    execution_ms: float
    input_bytes_length: int


class EncodingRepairResponse(BaseModel):
    result: EncodingRepairResult
    meta: EncodingRepairMeta


@dataclass
class CandidateResult:
    encoding: str
    text: str
    score: float
    had_error: bool
    bad_ratio: float = 0.0


# Auto モードで試行するエンコーディング候補
AUTO_CANDIDATE_ENCODINGS: List[str] = [
    "utf-8",
    "cp932",    # Windows-31J / Shift_JIS 相当
    "euc_jp",
    "iso2022_jp",  # メール由来テキスト用。8ビットバイトを含む入力では strict デコードが失敗し、had_error ペナルティで自然に排除される
    "cp1252",  # 西欧テキスト用。latin1 とは 0x80–0x9F の範囲だけが異なり、C1 制御文字ではなく約物として読める
]


def _decode_base64(raw_bytes_base64: str) -> Tuple[Optional[bytes], Optional[str]]:
    """Base64 文字列をデコード。失敗時は (None, 'error_status') を返す。"""
    try:
        decoded = base64.b64decode(raw_bytes_base64, validate=True)
        return decoded, None
    except Exception:
        return None, "invalid_base64"


def _score_text(text: str, had_error: bool) -> float:
    """
    非常にシンプルなスコアリング関数。

    - 日本語らしい文字（ひらがな・カタカナ・漢字）の比率
    - 制御文字（タブ/改行以外）の比率
    - デコードエラー発生フラグ

    を元にラフなスコアを算出する。
    """
    if not text:
        return -1.0

    length = len(text)
    jp_count = 0
    hw_count = 0
    bad_control = 0

    for ch in text:
        code = ord(ch)
        # ひらがな・カタカナ・漢字（全角）
        if (
            0x3040 <= code <= 0x309F  # ひらがな
            or 0x30A0 <= code <= 0x30FF  # カタカナ
            or 0x4E00 <= code <= 0x9FFF  # CJK
        ):
            jp_count += 1
        elif 0xFF66 <= code <= 0xFF9D:  # 半角カナ
            # 半角カナは日本語の証拠として数えない。UTF-8 のラテン文字を
            # cp932 で誤読すると半角カナが大量に現れるため、むしろ
            # 誤デコードの兆候としてペナルティを与える（実テキストで
            # 半角カナが支配的になることは稀）。
            hw_count += 1
        # 制御文字（タブ/改行以外）と C1 制御文字（U+0080–U+009F）はペナルティ。
        # C1 は cp1252 の約物を latin1 で誤読した場合などに現れる。
        if (code < 32 and ch not in ("\t", "\r", "\n")) or 0x80 <= code <= 0x9F:
            bad_control += 1

    jp_ratio = jp_count / length
    hw_ratio = hw_count / length
    bad_ratio = bad_control / length

    score = jp_ratio - (bad_ratio * 2.0) - (hw_ratio * 1.0)
    if had_error:
        score -= 0.5

    return score


def _bad_ratio(text: str) -> float:
    """制御文字（タブ/改行以外の C0 と C1）と私用領域の比率。

    私用領域（U+E000–U+F8FF）が現れる読みは、定義上どこかの
    デコードが外れているため、常に「悪い読み」として数える。
    """
    if not text:
        return 0.0
    bad = sum(
        1 for ch in text
        if (ord(ch) < 32 and ch not in ("\t", "\r", "\n"))
        or 0x80 <= ord(ch) <= 0x9F
        or 0xE000 <= ord(ch) <= 0xF8FF
    )
    return bad / len(text)


def _jp_count(text: str) -> int:
    """ひらがな・カタカナ・漢字の文字数（日本語の証拠の絶対量）。"""
    return sum(
        1 for ch in text
        if 0x3040 <= ord(ch) <= 0x309F
        or 0x30A0 <= ord(ch) <= 0x30FF
        or 0x4E00 <= ord(ch) <= 0x9FFF
    )


def _hw_count(text: str) -> int:
    """半角カナの文字数。"""
    return sum(1 for ch in text if 0xFF66 <= ord(ch) <= 0xFF9D)


def _kana_count(text: str) -> int:
    """ひらがな・全角カタカナの文字数（半角カナは含まない）。"""
    return sum(
        1 for ch in text
        if 0x3040 <= ord(ch) <= 0x309F or 0x30A0 <= ord(ch) <= 0x30FF
    )


def _jp_ratio(text: str) -> float:
    return _jp_count(text) / len(text) if text else 0.0


def _has_latin(text: str) -> bool:
    return any("a" <= ch <= "z" or "A" <= ch <= "Z" for ch in text)


def _is_plausible_text(candidate) -> bool:
    """誤りのないデコードで、文字が支配的な「文章らしい」候補か。

    短いラテン／ギリシャ文字の単語は、バイト列が日本語のレガシー
    符号化としても偶然読めてしまう。文章らしい代替候補がある
    場合は、そちらを正とするための判定。
    """
    if candidate is None or candidate.had_error or not candidate.text:
        return False
    if candidate.bad_ratio > 0.0:
        return False
    letters = sum(1 for ch in candidate.text if ch.isalpha())
    if letters < 2 or letters / len(candidate.text) < 0.7:
        return False
    ordinary_punct = set(" \t.,;:!?'\"-()")
    symbols = sum(1 for ch in candidate.text
                  if not ch.isalpha() and not ch.isdigit()
                  and ch not in ordinary_punct)
    if symbols / len(candidate.text) > 0.15:
        return False
    # 日本語バイト列を cp1252 で読むと頻出するが、西欧の文章には
    # 単独では現れない非文字の記号（µ、±、¸、×、÷、スペーシング
    # アクセント類）。これらを含む読みは文字化け側と判断する。
    # þ や ð のような実在言語の文字は対象にしない（アイスランド
    # 語の正当な入力を守るためで、そちらの競合読みは私用領域の
    # ペナルティで退ける）。
    mojibake_indicators = set("µ±¸×÷´¨`")
    return not any(ch in mojibake_indicators for ch in candidate.text)


def _try_decode(raw: bytes, encoding: str) -> CandidateResult:
    """指定エンコーディングでデコードし、スコア付き候補として返す。"""
    had_error = False
    try:
        text = raw.decode(encoding, errors="strict")
    except UnicodeDecodeError:
        # strict でダメなら ignore で文字を落としつつデコード
        text = raw.decode(encoding, errors="ignore")
        had_error = True

    score = _score_text(text, had_error)
    return CandidateResult(encoding=encoding, text=text, score=score,
                           had_error=had_error, bad_ratio=_bad_ratio(text))


def _auto_repair(raw: bytes, target_encoding: str) -> Tuple[str, bool, Optional[str], float, str]:
    """
    Auto モードの中核ロジック。
    - 複数エンコーディング候補でデコード
    - スコアが最も高いものを採用
    - ただし UTF-8 との差が小さい場合は UTF-8 を優先して「変更なし」とする
    """
    input_len = len(raw)

    candidates: List[CandidateResult] = []
    for enc in AUTO_CANDIDATE_ENCODINGS:
        candidates.append(_try_decode(raw, enc))

    # ベースラインとして utf-8 を探す
    utf8_candidate = next((c for c in candidates if c.encoding == "utf-8"), None)

    # 最良候補
    best = max(candidates, key=lambda c: c.score, default=None)

    if best is None or utf8_candidate is None:
        # 何もまともにデコードできなかった場合
        try:
            fallback_text = raw.decode("utf-8", errors="ignore")
        except Exception:
            fallback_text = ""
        return fallback_text, False, None, 0.0, "no_meaningful_output"

    # スコア差で安全判定
    margin = 0.15  # UTF-8 と比べてこれ以上改善していれば変更を採用
    if not utf8_candidate.had_error and utf8_candidate.bad_ratio == 0.0:
        # UTF-8 として無欠落・制御文字なしで読める入力は「正常な UTF-8」
        # である可能性が高い。壊れたデコード（had_error）での上書きは
        # 一切しない。無欠落の候補で上書きするのは、スコア差に加えて
        # 日本語の証拠が絶対量で十分な場合だけに限る（短いラテン文字
        # 文字列が EUC-JP の漢字と偶然一致して誤変換されるのを防ぐ）。
        if (
            best.encoding != "utf-8"
            and not best.had_error
            and best.score > utf8_candidate.score + 0.35
            and _jp_count(best.text) >= 3
            and _kana_count(best.text) >= 1
        ):
            score = best.score
            if _jp_count(best.text) < 8:
                # 証拠が少量の上書きは信頼度を抑える
                score = min(score, 0.6)
            detected_path = f"{best.encoding}->{target_encoding}"
            return best.text, True, detected_path, score, "ok"
        return utf8_candidate.text, False, "utf-8->" + target_encoding, utf8_candidate.score, "ok"
    if best.encoding == "utf-8" or best.score <= utf8_candidate.score + margin:
        # UTF-8 と大差ないか、UTF-8 が最良 → 変更しない
        return utf8_candidate.text, False, "utf-8->" + target_encoding, utf8_candidate.score, "ok"

    # 半角カナの優先：CP932 の半角カナ列は EUC-JP の漢字としても
    # 読めてしまうが、半角カナが支配的で誤りのない CP932 候補が
    # ある場合はそちらが本来の読みである可能性が高い。
    cp932_candidate = next((c for c in candidates
                            if c.encoding == "cp932"), None)
    if (
        best.encoding == "euc_jp"
        and _kana_count(best.text) == 0
        and best.had_error
        and cp932_candidate is not None
        and not cp932_candidate.had_error
        and cp932_candidate.text
        and _hw_count(cp932_candidate.text) / len(cp932_candidate.text) >= 0.5
    ):
        return (cp932_candidate.text, True,
                f"cp932->{target_encoding}", 0.6, "ok")

    # 文章らしい代替候補の保護：UTF-8／cp1252 として誤りなく
    # 文章らしく読める入力を、かなを含まない日本語候補で
    # 上書きしない（短い西欧・ギリシャ文字の単語の誤変換防止）。
    if best.encoding in ("cp932", "euc_jp", "iso2022_jp") \
            and _kana_count(best.text) == 0 \
            and (best.had_error
                 or (_jp_ratio(best.text) < 1.0
                     and _has_latin(best.text))):
        for alt in (utf8_candidate,
                    next((c for c in candidates
                          if c.encoding == "cp1252"), None)):
            if alt is not None and _is_plausible_text(alt):
                return (alt.text, False,
                        f"{alt.encoding}->{target_encoding}",
                        alt.score, "ok")

    # 勝者自身の健全性：制御文字を多く含むデコード結果は、どの符号化
    # でも「修復されたテキスト」とはみなさない（全バイト値のような
    # 入力が漢字混じりの出力で勝ってしまう場合への対策）。
    if best.bad_ratio > 0.05:
        fallback = next((c for c in candidates if c.encoding == "cp1252"),
                        utf8_candidate)
        return fallback.text, False, None, -0.8, "low_confidence"

    # 証拠の下限：勝者が「らしくない」場合は修復を名乗らない。
    # - cp1252（ほぼ恒等写像）が制御文字だらけの出力で勝つのは
    #   ランダムバイト列の典型で、正規の西欧テキストとは区別する
    # - 日本語の証拠が皆無でスコアも低い勝者は根拠が薄い
    # （半角カナのみの CP932 は hw の証拠があるため対象外）
    identity_candidate = next((c for c in candidates if c.encoding == "cp1252"), None)
    if identity_candidate is not None:
        if best.encoding == "cp1252" and best.bad_ratio > 0.0:
            return identity_candidate.text, False, None, -0.8, "low_confidence"
        if (
            best.encoding != "cp1252"
            and _jp_count(best.text) + _hw_count(best.text) == 0
            and best.score < 0.1
        ):
            return identity_candidate.text, False, None, -0.8, "low_confidence"

    # 曖昧さ：次点のレガシー候補と僅差なら、信頼度を抑えて申告する
    others = [c for c in candidates if c.encoding not in ("utf-8", best.encoding)]
    if others and best.score - max(c.score for c in others) <= 0.05:
        detected_path = f"{best.encoding}->{target_encoding}"
        return best.text, True, detected_path, min(best.score, 0.0), "ambiguous"

    # UTF-8 より明確に良いエンコーディングが見つかった
    detected_path = f"{best.encoding}->{target_encoding}"
    return best.text, True, detected_path, best.score, "ok"


def _manual_repair(
    raw: bytes,
    assume_current_encoding: Optional[str],
    target_encoding: str,
) -> Tuple[str, bool, Optional[str], float, str]:
    """
    Manual モード。

    v2.0 ではシンプルに：
    - raw バイト列を assume_current_encoding でデコード
    - そのテキストを target_encoding として返す（通常 target_encoding == assume_current_encoding）

    という動作とする。
    """
    if not assume_current_encoding:
        # manual なのにエンコーディングが指定されていない
        return "", False, None, 0.0, "invalid_manual_mode_params"

    try:
        text = raw.decode(assume_current_encoding, errors="strict")
        had_error = False
    except UnicodeDecodeError:
        # どうしても無理な場合は ignore で復元
        text = raw.decode(assume_current_encoding, errors="ignore")
        had_error = True
    except LookupError:
        # 未知のエンコーディング名（v1 の invalid_encoding_name 相当）
        return "", False, None, 0.0, "invalid_encoding_name"

    # changed は「UTF-8 として読んだ場合と実際に変わったか」で判定する。
    # 何も変わらない入力に changed=True を付けない。
    baseline = raw.decode("utf-8", errors="ignore")
    changed = text != baseline
    status = "decode_error" if had_error else "ok"
    score = _score_text(text, had_error)
    detected_path = f"{assume_current_encoding}->{target_encoding}"
    return text, changed, detected_path, score, status


def repair_encoding_v2(request: EncodingRepairRequestV2) -> EncodingRepairResponse:
    """
    v2.0 のメインエントリ。

    - Base64 をデコード
    - mode に応じて auto / manual ロジックを実行
    - Safe filter ポリシーに基づき result/meta を組み立てる
    """
    started = time.perf_counter()

    raw, base64_error = _decode_base64(request.raw_bytes_base64)
    if base64_error is not None or raw is None:
        elapsed = (time.perf_counter() - started) * 1000.0
        result = EncodingRepairResult(
            fixed_text="",
            target_encoding=request.target_encoding,
            changed=False,
        )
        meta = EncodingRepairMeta(
            mode_used=request.mode,
            detected_path=None,
            confidence=0.0,
            status=base64_error or "invalid_base64",
            execution_ms=elapsed,
            input_bytes_length=0,
        )
        return EncodingRepairResponse(result=result, meta=meta)

    if request.mode == "manual":
        fixed_text, changed, detected_path, score, status = _manual_repair(
            raw=raw,
            assume_current_encoding=request.assume_current_encoding,
            target_encoding=request.target_encoding,
        )
    else:
        fixed_text, changed, detected_path, score, status = _auto_repair(
            raw=raw,
            target_encoding=request.target_encoding,
        )

    elapsed = (time.perf_counter() - started) * 1000.0
    input_len = len(raw)

    # スコアをそのまま 0〜1 に正規化はしていないが、便宜上 0〜1 クランプ。
    # リクエスト自体の誤りを表す status では信頼度を 0 にする。
    if status in ("invalid_base64", "invalid_manual_mode_params",
                  "invalid_encoding_name"):
        confidence = 0.0
    else:
        confidence = max(0.0, min(1.0, (score + 1.0) / 2.0))

    result = EncodingRepairResult(
        fixed_text=fixed_text,
        target_encoding=request.target_encoding,
        changed=changed,
    )
    meta = EncodingRepairMeta(
        mode_used=request.mode,
        detected_path=detected_path,
        confidence=confidence,
        status=status,
        execution_ms=elapsed,
        input_bytes_length=input_len,
    )
    return EncodingRepairResponse(result=result, meta=meta)

