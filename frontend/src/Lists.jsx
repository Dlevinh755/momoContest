import { useCallback, useEffect, useState } from "react";
import { ArrowUpRight, ChevronLeft, Copy, Loader2, MapPin, Plus, Trash2 } from "lucide-react";
import { api } from "./api.js";
import { formatPrice, mapsUrl, placeAddress } from "./placeText.js";
import { listUrl, notInList, toggleId, VISIBILITY_LABEL } from "./shareLinks.js";

const field =
  "w-full rounded-xl border border-orange-100 bg-orange-50/60 px-3 py-2.5 text-sm outline-none transition focus:border-brand-500 focus:bg-white dark:border-stone-700 dark:bg-stone-900 dark:focus:bg-stone-950";
const btn = "rounded-full px-3 py-1.5 text-xs font-bold transition disabled:opacity-40";
const primary = `${btn} bg-brand-500 text-white hover:bg-brand-600`;
const ghost = `${btn} bg-stone-100 text-stone-600 hover:bg-stone-200 dark:bg-stone-800 dark:text-stone-300`;

const ownerName = (o) => o?.display_name || o?.username || "một người bạn";

/* ---------- Thẻ quán gọn, chỉ đọc (trang list, trang chia sẻ) ---------- */
export function PlaceMini({ card, onSave, saving }) {
  const p = card.place;
  const price = formatPrice(p);
  const where = placeAddress(p);
  return (
    <li className="rounded-2xl border border-orange-100 p-3 dark:border-stone-800">
      <div className="flex items-start gap-2">
        <div className="min-w-0 flex-1">
          <h4 className="font-bold leading-snug">{p.name}</h4>
          {where && <p className="mt-0.5 text-sm text-stone-500">{where}</p>}
          <div className="mt-1.5 flex flex-wrap items-center gap-1.5">
            {p.category && <span className="rounded-full bg-brand-100 px-2 py-0.5 text-xs font-semibold text-brand-700 dark:bg-brand-500/15 dark:text-brand-400">{p.category}</span>}
            {price && <span className="rounded-full bg-brand-500 px-2.5 py-0.5 text-xs font-bold tabular-nums text-white">{price}</span>}
            {p.dishes?.slice(0, 4).map((d) => (
              <span key={d} className="rounded-full bg-stone-100 px-2 py-0.5 text-xs text-stone-600 dark:bg-stone-800 dark:text-stone-300">{d}</span>
            ))}
          </div>
          {p.review && <p className="mt-1.5 line-clamp-3 text-sm text-stone-600 dark:text-stone-300">{p.review}</p>}
          {card.stars ? (
            <p className="mt-1.5 text-sm">
              <span className="font-semibold text-amber-500">{"★".repeat(card.stars)}</span>
              {card.comment && <span className="ml-1.5 italic text-stone-600 dark:text-stone-300">“{card.comment}”</span>}
            </p>
          ) : null}
          <div className="mt-2 flex flex-wrap items-center gap-x-4 gap-y-1 text-xs text-stone-500">
            <a href={mapsUrl(p)} target="_blank" rel="noreferrer" className="flex items-center gap-1 hover:text-brand-600">
              <MapPin className="size-3.5" /> Bản đồ
            </a>
            {card.source?.url && (
              <a href={card.source.url} target="_blank" rel="noreferrer" className="flex min-w-0 items-center gap-1 hover:text-brand-600">
                <span className="max-w-[12rem] truncate">{card.source.title || "Video gốc"}</span>
                <ArrowUpRight className="size-3.5 shrink-0" />
              </a>
            )}
          </div>
        </div>
        {onSave && (
          <button onClick={() => onSave([card.ref])} disabled={saving} className={primary}>Lưu quán</button>
        )}
      </div>
    </li>
  );
}

/* ---------- Xem một danh sách (của bạn bè, hoặc qua link) ---------- */
export function ListView({ data, onSave, saving, onBack }) {
  const { list, places } = data;
  return (
    <div className="space-y-4 pb-4">
      {onBack && (
        <button onClick={onBack} className="flex items-center gap-1 text-sm font-semibold text-stone-500 hover:text-brand-600">
          <ChevronLeft className="size-4" /> Quay lại
        </button>
      )}
      <header>
        <h2 className="text-xl font-extrabold leading-tight">{list.name}</h2>
        <p className="mt-0.5 text-sm text-stone-500">{list.count} quán · của {ownerName(list.owner)}</p>
        {list.description && <p className="mt-2 text-sm text-stone-600 dark:text-stone-300">{list.description}</p>}
      </header>
      {onSave && places.length > 0 && (
        <button onClick={() => onSave(null)} disabled={saving}
          className="flex w-full items-center justify-center gap-2 rounded-full bg-brand-500 py-3 font-bold text-white hover:bg-brand-600 disabled:opacity-50">
          {saving && <Loader2 className="size-4 animate-spin" />} Lưu tất cả {places.length} quán
        </button>
      )}
      {places.length === 0 ? (
        <p className="text-sm text-stone-500">Danh sách này chưa có quán nào.</p>
      ) : (
        <ul className="space-y-3">
          {places.map((c) => <PlaceMini key={c.ref} card={c} onSave={onSave} saving={saving} />)}
        </ul>
      )}
    </div>
  );
}

/* ---------- Danh sách của bạn bè (trong tờ Bạn bè) ---------- */
export function FriendLists({ friend, onBack, onToast, onSaved }) {
  const [lists, setLists] = useState(null);
  const [view, setView] = useState(null);
  const [saving, setSaving] = useState(false);

  useEffect(() => {
    api.friendLists(friend.id).then(setLists).catch((e) => onToast(e.message));
  }, [friend.id, onToast]);

  const open = async (id) => {
    try {
      setView({ id, data: await api.list(id) });
    } catch (e) {
      onToast(e.message);
    }
  };

  const save = async (ids) => {
    setSaving(true);
    try {
      const r = await api.saveShared({ list_id: view.id, place_ids: ids });
      onToast(r.saved || r.already ? `Đã lưu ${r.saved} quán${r.already ? `, ${r.already} quán bạn đã có` : ""}.` : "Không có quán nào để lưu.");
      if (r.saved) onSaved?.();
    } catch (e) {
      onToast(e.message);
    } finally {
      setSaving(false);
    }
  };

  if (view) return <ListView data={view.data} onSave={save} saving={saving} onBack={() => setView(null)} />;

  return (
    <div className="space-y-3 pb-4">
      <button onClick={onBack} className="flex items-center gap-1 text-sm font-semibold text-stone-500 hover:text-brand-600">
        <ChevronLeft className="size-4" /> Bạn bè
      </button>
      <h3 className="text-base font-extrabold">Danh sách của {friend.display_name || friend.username}</h3>
      {!lists ? (
        <div className="grid place-items-center py-6"><Loader2 className="size-5 animate-spin text-brand-500" /></div>
      ) : lists.length === 0 ? (
        <p className="text-sm text-stone-500">Bạn này chưa chia sẻ danh sách nào.</p>
      ) : (
        <ul className="space-y-2">
          {lists.map((l) => (
            <li key={l.id}>
              <button onClick={() => open(l.id)} className="w-full rounded-2xl border border-orange-100 p-3 text-left hover:bg-orange-50/60 dark:border-stone-800">
                <p className="font-bold">{l.name}</p>
                <p className="text-xs text-stone-500">{l.count} quán{l.description ? ` · ${l.description}` : ""}</p>
              </button>
            </li>
          ))}
        </ul>
      )}
    </div>
  );
}

/* ---------- Soạn một danh sách của mình ---------- */
function ListEditor({ listId, places, onBack, onChanged, onToast }) {
  const [data, setData] = useState(null);
  const [name, setName] = useState("");
  const [desc, setDesc] = useState("");
  const [adding, setAdding] = useState(false);
  const [picked, setPicked] = useState([]);
  const [confirmDelete, setConfirmDelete] = useState(false);

  const load = useCallback(async () => {
    try {
      const d = await api.list(listId);
      setData(d);
      setName(d.list.name);
      setDesc(d.list.description || "");
    } catch (e) {
      onToast(e.message);
    }
  }, [listId, onToast]);

  useEffect(() => {
    load();
  }, [load]);

  const patch = async (fields, msg) => {
    try {
      await api.updateList(listId, fields);
      if (msg) onToast(msg);
      await load();
      onChanged();
    } catch (e) {
      onToast(e.message);
    }
  };

  const remove = async (ref) => {
    try {
      await api.removeFromList(listId, ref);
      await load();
      onChanged();
    } catch (e) {
      onToast(e.message);
    }
  };

  const addPicked = async () => {
    try {
      await api.addToList(listId, picked);
      setPicked([]);
      setAdding(false);
      await load();
      onChanged();
    } catch (e) {
      onToast(e.message);
    }
  };

  const del = async () => {
    try {
      await api.deleteList(listId);
      onChanged();
      onBack();
    } catch (e) {
      onToast(e.message);
    }
  };

  if (!data) return <div className="grid place-items-center py-10"><Loader2 className="size-6 animate-spin text-brand-500" /></div>;

  const { list } = data;
  const link = list.share_token ? listUrl(window.location.origin, list.share_token) : "";
  const candidates = notInList(places, data.places.map((c) => c.ref));
  const copy = async () => {
    try {
      await navigator.clipboard.writeText(link);
      onToast("Đã sao chép link chia sẻ.");
    } catch {
      onToast(link);
    }
  };

  return (
    <div className="space-y-4 pb-4">
      <button onClick={onBack} className="flex items-center gap-1 text-sm font-semibold text-stone-500 hover:text-brand-600">
        <ChevronLeft className="size-4" /> Danh sách của tôi
      </button>

      <div className="space-y-2">
        <input className={`${field} font-bold`} value={name} maxLength={80} aria-label="Tên danh sách"
          onChange={(e) => setName(e.target.value)} onBlur={() => name.trim() && name.trim() !== list.name && patch({ name })} />
        <textarea className={`${field} resize-none`} rows={2} maxLength={300} placeholder="Mô tả (tuỳ chọn)" aria-label="Mô tả"
          value={desc} onChange={(e) => setDesc(e.target.value)}
          onBlur={() => desc.trim() !== (list.description || "") && patch({ description: desc.trim() || null })} />
      </div>

      <div className="rounded-2xl border border-orange-100 p-3 dark:border-stone-800">
        <label className="flex items-center justify-between gap-3 text-sm">
          <span className="font-semibold">Ai xem được</span>
          <select value={list.visibility} onChange={(e) => patch({ visibility: e.target.value })} aria-label="Ai xem được"
            className="rounded-lg border border-orange-100 bg-white px-2 py-1 text-sm font-semibold dark:border-stone-700 dark:bg-stone-900">
            {Object.entries(VISIBILITY_LABEL).map(([k, v]) => <option key={k} value={k}>{v}</option>)}
          </select>
        </label>
        <p className="mt-1 text-xs text-stone-500">
          {list.visibility === "private" && "Chỉ mình bạn thấy danh sách này."}
          {list.visibility === "friends" && "Bạn bè thấy trong tờ Bạn bè và lưu được quán về thư viện của họ."}
          {list.visibility === "link" && "Bạn bè và bất kỳ ai có link đều xem được, không cần đăng nhập."}
        </p>
        {list.visibility !== "private" && (
          <label className="mt-2 flex items-center gap-2 text-sm">
            <input type="checkbox" checked={list.show_ratings} onChange={(e) => patch({ show_ratings: e.target.checked })} />
            Kèm sao và nhận xét của tôi
          </label>
        )}
        {link && (
          <div className="mt-3">
            <div className="flex items-center gap-2">
              <input readOnly value={link} aria-label="Link chia sẻ" className={`${field} min-w-0 text-xs`} onFocus={(e) => e.target.select()} />
              <button onClick={copy} className={primary} aria-label="Sao chép link"><Copy className="size-3.5" /></button>
            </div>
            <button onClick={async () => { try { await api.regenListLink(listId); onToast("Đã đổi link; link cũ không còn dùng được."); await load(); } catch (e) { onToast(e.message); } }}
              className="mt-1.5 text-xs font-semibold text-stone-400 hover:text-brand-600">Đổi link mới</button>
          </div>
        )}
      </div>

      <section>
        <div className="mb-2 flex items-center justify-between">
          <h3 className="text-sm font-extrabold">Quán trong danh sách <span className="text-xs font-semibold text-stone-400">{data.places.length}</span></h3>
          <button onClick={() => setAdding((v) => !v)} className={ghost}><Plus className="inline size-3.5" /> Thêm quán</button>
        </div>
        {adding && (
          <div className="mb-3 rounded-2xl bg-orange-50/60 p-3 dark:bg-stone-900">
            {candidates.length === 0 ? (
              <p className="text-sm text-stone-500">Mọi quán bạn đã lưu đều đã nằm trong danh sách này.</p>
            ) : (
              <>
                <ul className="max-h-56 space-y-1 overflow-y-auto">
                  {candidates.map((e) => (
                    <li key={e.id}>
                      <label className="flex items-center gap-2 text-sm">
                        <input type="checkbox" checked={picked.includes(e.id)} onChange={() => setPicked(toggleId(picked, e.id))} />
                        <span className="truncate">{e.place.name}</span>
                      </label>
                    </li>
                  ))}
                </ul>
                <button onClick={addPicked} disabled={!picked.length} className={`${primary} mt-2`}>Thêm {picked.length || ""} quán</button>
              </>
            )}
          </div>
        )}
        {data.places.length === 0 ? (
          <p className="text-sm text-stone-500">Chưa có quán nào. Bấm "Thêm quán" hoặc dùng "Thêm vào danh sách" trên thẻ quán.</p>
        ) : (
          <ul className="space-y-2">
            {data.places.map((c) => (
              <li key={c.ref} className="flex items-center gap-2 rounded-xl border border-orange-100 px-3 py-2 dark:border-stone-800">
                <div className="min-w-0 flex-1">
                  <p className="truncate text-sm font-semibold">{c.place.name}</p>
                  <p className="truncate text-xs text-stone-500">{placeAddress(c.place)}</p>
                </div>
                <button onClick={() => remove(c.ref)} aria-label={`Bỏ ${c.place.name} khỏi danh sách`} className="p-1.5 text-stone-400 hover:text-rose-600">
                  <Trash2 className="size-4" />
                </button>
              </li>
            ))}
          </ul>
        )}
      </section>

      <div className="border-t border-orange-100 pt-3 dark:border-stone-800">
        {!confirmDelete ? (
          <button onClick={() => setConfirmDelete(true)} className="text-sm font-semibold text-stone-400 hover:text-rose-600">Xoá danh sách…</button>
        ) : (
          <div className="flex items-center gap-2 text-sm">
            <span>Xoá danh sách này? Các quán vẫn còn trong thư viện.</span>
            <button onClick={() => setConfirmDelete(false)} className={ghost}>Huỷ</button>
            <button onClick={del} className={`${btn} bg-rose-600 text-white`}>Xoá</button>
          </div>
        )}
      </div>
    </div>
  );
}

/* ---------- Danh sách của tôi ---------- */
export default function ListsPanel({ places, onChanged, onToast, initialId }) {
  const [lists, setLists] = useState(null);
  const [openId, setOpenId] = useState(initialId ?? null);
  const [name, setName] = useState("");
  const [busy, setBusy] = useState(false);

  const load = useCallback(async () => {
    try {
      setLists(await api.lists());
    } catch (e) {
      onToast(e.message);
    }
  }, [onToast]);

  useEffect(() => {
    load();
  }, [load]);

  const changed = () => {
    load();
    onChanged?.();
  };

  const create = async (e) => {
    e.preventDefault();
    if (!name.trim()) return;
    setBusy(true);
    try {
      const l = await api.createList(name.trim());
      setName("");
      changed();
      setOpenId(l.id);
    } catch (err) {
      onToast(err.message);
    } finally {
      setBusy(false);
    }
  };

  if (openId != null) {
    return <ListEditor listId={openId} places={places} onToast={onToast} onChanged={changed}
      onBack={() => { setOpenId(null); load(); }} />;
  }

  return (
    <div className="space-y-4 pb-4">
      <form onSubmit={create} className="flex gap-2">
        <input className={field} placeholder="Tên danh sách mới (vd: Ốc Quận 4)" value={name} maxLength={80}
          onChange={(e) => setName(e.target.value)} aria-label="Tên danh sách mới" />
        <button disabled={!name.trim() || busy} className={primary}>Tạo</button>
      </form>
      {!lists ? (
        <div className="grid place-items-center py-6"><Loader2 className="size-5 animate-spin text-brand-500" /></div>
      ) : lists.length === 0 ? (
        <p className="text-sm text-stone-500">Chưa có danh sách nào. Gom những quán yêu thích vào một danh sách rồi chia sẻ cho bạn bè.</p>
      ) : (
        <ul className="space-y-2">
          {lists.map((l) => (
            <li key={l.id}>
              <button onClick={() => setOpenId(l.id)} className="w-full rounded-2xl border border-orange-100 p-3 text-left hover:bg-orange-50/60 dark:border-stone-800">
                <p className="flex items-center gap-2 font-bold">
                  {l.name}
                  <span className="rounded bg-stone-100 px-1.5 text-[0.65rem] font-semibold text-stone-500 dark:bg-stone-800">{VISIBILITY_LABEL[l.visibility]}</span>
                </p>
                <p className="text-xs text-stone-500">{l.count} quán{l.description ? ` · ${l.description}` : ""}</p>
              </button>
            </li>
          ))}
        </ul>
      )}
    </div>
  );
}

/* ---------- "Thêm vào danh sách" trên thẻ quán ---------- */
export function ListMembership({ entry, lists, onChanged, onToast, onCreate }) {
  const [busy, setBusy] = useState(null);

  const toggle = async (l) => {
    setBusy(l.id);
    try {
      if (l.place_ids.includes(entry.id)) await api.removeFromList(l.id, entry.id);
      else await api.addToList(l.id, [entry.id]);
      onChanged();
    } catch (e) {
      onToast(e.message);
    } finally {
      setBusy(null);
    }
  };

  return (
    <div className="text-xs text-stone-500">
      <p className="mb-1 font-semibold">Thêm vào danh sách:</p>
      {lists.length === 0 ? (
        <button onClick={onCreate} className="font-semibold text-brand-600 hover:underline">Tạo danh sách đầu tiên</button>
      ) : (
        <div className="flex flex-wrap gap-1.5">
          {lists.map((l) => {
            const on = l.place_ids.includes(entry.id);
            return (
              <button key={l.id} onClick={() => toggle(l)} disabled={busy === l.id} aria-pressed={on}
                className={`rounded-full px-2.5 py-1 font-semibold transition ${on ? "bg-brand-500 text-white" : "bg-stone-100 text-stone-600 dark:bg-stone-800 dark:text-stone-300"}`}>
                {on ? "✓ " : "+ "}{l.name}
              </button>
            );
          })}
          <button onClick={onCreate} className="rounded-full px-2.5 py-1 font-semibold text-brand-600 hover:underline">+ Danh sách mới</button>
        </div>
      )}
    </div>
  );
}
