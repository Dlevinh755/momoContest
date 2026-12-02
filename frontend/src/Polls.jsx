import { useEffect, useState } from "react";
import { Check, Loader2 } from "lucide-react";
import { api } from "./api.js";
import { canClosePoll, pollShares, pollStatus } from "./chatLogic.js";
import { placeAddress } from "./placeText.js";

const field =
  "w-full rounded-xl border border-orange-100 bg-orange-50/60 px-3 py-2.5 text-sm outline-none transition focus:border-brand-500 focus:bg-white dark:border-stone-700 dark:bg-stone-900";
const btn = "rounded-full px-3 py-1.5 text-xs font-bold transition disabled:opacity-40";
const primary = `${btn} bg-brand-500 text-white hover:bg-brand-600`;
const ghost = `${btn} bg-stone-100 text-stone-600 hover:bg-stone-200 dark:bg-stone-800 dark:text-stone-300`;

const who = (u) => u.display_name || u.username;

/* ---------- Một bình chọn: ai chọn gì là công khai, đổi phiếu được cho đến khi đóng ---------- */
export function PollCard({ poll, conv, meId, onVote, onClose, onRevote }) {
  const open = poll.status === "open";
  const shares = pollShares(poll);
  return (
    <section className="mx-auto w-full max-w-sm rounded-2xl border border-orange-100 bg-white p-3 text-sm shadow-sm dark:border-stone-700 dark:bg-stone-900" aria-label={`Bình chọn: ${poll.question}`}>
      <div className="mb-2 flex items-start justify-between gap-2">
        <h4 className="font-bold leading-snug">{poll.question}</h4>
        <span className={`shrink-0 rounded-full px-2 py-0.5 text-[0.65rem] font-bold ${open ? "bg-emerald-100 text-emerald-700 dark:bg-emerald-500/15 dark:text-emerald-400" : "bg-stone-100 text-stone-500 dark:bg-stone-800"}`}>
          {pollStatus(poll)}
        </span>
      </div>
      <ul className="space-y-1.5">
        {poll.options.map((o, i) => {
          const p = o.card?.place || {};
          const voters = poll.votes.filter((v) => v.option_index === i);
          const mine = poll.my_vote === i;
          const winner = poll.winners.includes(i);
          return (
            <li key={i}>
              <button type="button" disabled={!open} onClick={() => onVote(poll, i)} aria-pressed={mine}
                className={`relative w-full overflow-hidden rounded-xl border p-2 text-left transition disabled:cursor-default ${
                  mine ? "border-brand-500" : winner ? "border-emerald-400" : "border-stone-200 dark:border-stone-700"} ${open ? "hover:border-brand-400" : ""}`}>
                <span aria-hidden className={`absolute inset-y-0 left-0 ${winner ? "bg-emerald-100 dark:bg-emerald-500/15" : "bg-orange-100/70 dark:bg-stone-800"}`} style={{ width: `${shares[i]}%` }} />
                <span className="relative flex items-center gap-2">
                  <span className="min-w-0 flex-1">
                    <span className="block truncate font-semibold">{p.name || "Quán"}{winner && !poll.tie ? " 🏆" : ""}</span>
                    <span className="block truncate text-xs text-stone-500">{placeAddress(p)}</span>
                  </span>
                  {mine && <Check className="size-4 shrink-0 text-brand-600" aria-label="Phiếu của bạn" />}
                  <span className="shrink-0 text-xs font-bold tabular-nums text-stone-600 dark:text-stone-300">{poll.counts[i]} phiếu</span>
                </span>
                {voters.length > 0 && <span className="relative mt-0.5 block truncate text-[0.7rem] text-stone-500">{voters.map((v) => who(v.user)).join(", ")}</span>}
              </button>
            </li>
          );
        })}
      </ul>
      <div className="mt-2 flex items-center justify-between gap-2 text-xs text-stone-500">
        <span className="truncate">{poll.creator ? `${poll.creator} tạo` : ""}</span>
        <span className="flex shrink-0 gap-2">
          {!open && poll.tie && <button className={primary} onClick={() => onRevote(poll)}>Bình chọn lại giữa các quán hoà</button>}
          {canClosePoll(poll, conv, meId) && <button className={ghost} onClick={() => onClose(poll)}>Đóng bình chọn</button>}
        </span>
      </div>
    </section>
  );
}

const DEADLINES = [["", "Không giới hạn"], ["30", "30 phút"], ["60", "1 giờ"], ["180", "3 giờ"], ["1440", "1 ngày"]];

/* ---------- Tạo bình chọn từ 2–10 quán đã gửi vào nhóm ---------- */
export function PollComposer({ convId, onCreated, onClose, onToast }) {
  const [places, setPlaces] = useState(null);
  const [question, setQuestion] = useState("Tối nay ăn đâu?");
  const [picked, setPicked] = useState([]);
  const [deadline, setDeadline] = useState("");
  const [busy, setBusy] = useState(false);

  useEffect(() => {
    api.chatPlaces(convId).then(setPlaces).catch((e) => { onToast(e.message); onClose(); });
  }, [convId, onToast, onClose]);

  const toggle = (ref) => setPicked((xs) => (xs.includes(ref) ? xs.filter((x) => x !== ref) : xs.length < 10 ? [...xs, ref] : xs));
  const create = async () => {
    setBusy(true);
    try {
      const poll = await api.createPoll(convId, { question: question.trim(), refs: picked, closes_in_minutes: deadline ? Number(deadline) : null });
      onCreated(poll);
    } catch (e) {
      onToast(e.message);
    } finally {
      setBusy(false);
    }
  };

  return (
    <div className="space-y-2 rounded-2xl border border-orange-100 bg-white p-3 shadow-lg dark:border-stone-700 dark:bg-stone-900">
      <div className="flex items-center justify-between">
        <p className="text-sm font-bold">Tạo bình chọn</p>
        <button onClick={onClose} className={ghost}>Đóng</button>
      </div>
      <input className={field} maxLength={160} value={question} onChange={(e) => setQuestion(e.target.value)} placeholder="Câu hỏi, ví dụ: Tối nay ăn đâu?" aria-label="Câu hỏi bình chọn" />
      {places === null ? (
        <div className="grid place-items-center py-4"><Loader2 className="size-5 animate-spin text-brand-500" /></div>
      ) : places.length < 2 ? (
        <p className="text-sm text-stone-500">Nhóm cần có ít nhất 2 quán đã được gửi vào (nút + ở ô nhắn tin) thì mới bình chọn được.</p>
      ) : (
        <>
          <p className="text-xs text-stone-500">Chọn 2–10 quán đã gửi trong nhóm ({picked.length} đã chọn):</p>
          <ul className="max-h-48 space-y-0.5 overflow-y-auto">
            {places.map((p) => (
              <li key={p.ref}>
                <label className="flex cursor-pointer items-start gap-2 rounded-lg px-1.5 py-1.5 text-sm hover:bg-orange-50 dark:hover:bg-stone-800">
                  <input type="checkbox" className="mt-1" checked={picked.includes(p.ref)} onChange={() => toggle(p.ref)} />
                  <span className="min-w-0">
                    <span className="block truncate font-semibold">{p.card.place.name}</span>
                    <span className="block truncate text-xs text-stone-500">{placeAddress(p.card.place)}{p.sent_by ? ` · ${p.sent_by} gửi` : ""}</span>
                  </span>
                </label>
              </li>
            ))}
          </ul>
          <label className="flex items-center gap-2 text-xs text-stone-500">
            Tự đóng sau
            <select className="rounded-lg border border-orange-100 bg-orange-50/60 px-2 py-1 text-xs dark:border-stone-700 dark:bg-stone-900" value={deadline} onChange={(e) => setDeadline(e.target.value)}>
              {DEADLINES.map(([v, t]) => <option key={v} value={v}>{t}</option>)}
            </select>
          </label>
          <div className="flex justify-end">
            <button className={primary} disabled={busy || picked.length < 2 || !question.trim()} onClick={create}>
              {busy ? "Đang tạo…" : "Tạo bình chọn"}
            </button>
          </div>
        </>
      )}
    </div>
  );
}
