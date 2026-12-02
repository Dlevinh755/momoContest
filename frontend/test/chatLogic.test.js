import assert from "node:assert/strict";
import test from "node:test";
import {
  applyMessage, canDelete, canReport, joinUrl, markConversationRead, markDeleted, mergeMessages, notMembers,
  parseGroupPath, previewText, sendablePlaces, sortConversations, totalUnread,
} from "../src/chatLogic.js";

const msg = (id, sender, extra = {}) => ({ id, kind: "text", text: `t${id}`, sender: sender ? { id: sender } : null, ...extra });

test("mergeMessages loại trùng, sắp xếp, giữ tin đã xoá", () => {
  const a = [msg(1, 1), msg(3, 1)];
  assert.deepEqual(mergeMessages(a, [msg(2, 2), msg(3, 1)]).map((m) => m.id), [1, 2, 3]);
  assert.deepEqual(mergeMessages([], [msg(5, 1), msg(4, 1), msg(5, 1)]).map((m) => m.id), [4, 5]);
  const deleted = [{ ...msg(1, 1), deleted: true, text: null }];
  assert.equal(mergeMessages(deleted, [msg(1, 1)])[0].deleted, true); // tin SSE lặp lại không "sống lại" tin đã xoá
  assert.equal(a.length, 2); // không sửa mảng gốc
});

test("markDeleted", () => {
  const out = markDeleted([msg(1, 1, { card: { x: 1 } }), msg(2, 1)], 1);
  assert.deepEqual([out[0].deleted, out[0].text, out[0].card, out[1].deleted], [true, null, null, undefined]);
});

const convs = () => [
  { id: 1, unread: 0, last_message: msg(10, 2) },
  { id: 2, unread: 3, last_message: msg(20, 2) },
  { id: 3, unread: 0, last_message: null },
];

test("sortConversations / totalUnread", () => {
  assert.deepEqual(sortConversations(convs()).map((c) => c.id), [2, 1, 3]);
  assert.equal(totalUnread(convs()), 3);
});

test("applyMessage: tin từ người khác tăng chưa đọc và đưa lên đầu", () => {
  const r = applyMessage(convs(), { conversation_id: 1, message: msg(30, 2) }, 1, null);
  assert.deepEqual(r.convs.map((c) => [c.id, c.unread]), [[1, 1], [2, 3], [3, 0]]);
  assert.equal(r.missing, false);
});

test("applyMessage: không đếm tin của mình, tin hệ thống, hoặc cuộc trò chuyện đang mở", () => {
  const unread = (ev, open = null) => applyMessage(convs(), ev, 1, open).convs.find((c) => c.id === ev.conversation_id).unread;
  assert.equal(unread({ conversation_id: 1, message: msg(30, 1) }), 0);
  assert.equal(unread({ conversation_id: 1, message: msg(30, null, { kind: "system" }) }), 0);
  assert.equal(unread({ conversation_id: 1, message: msg(30, 2) }, 1), 0);
});

test("applyMessage: tin trùng bị bỏ, cuộc trò chuyện lạ được báo missing", () => {
  const dup = applyMessage(convs(), { conversation_id: 2, message: msg(20, 2) }, 1, null);
  assert.equal(dup.convs.find((c) => c.id === 2).unread, 3);
  assert.equal(applyMessage(convs(), { conversation_id: 99, message: msg(30, 2) }, 1, null).missing, true);
});

test("markConversationRead", () => {
  assert.equal(totalUnread(markConversationRead(convs(), 2)), 0);
});

test("previewText", () => {
  assert.equal(previewText(null, 1), "Chưa có tin nhắn");
  assert.equal(previewText(msg(1, 1), 1), "Bạn: t1");
  assert.equal(previewText(msg(1, 2), 1), "t1");
  assert.equal(previewText(msg(1, 2, { deleted: true }), 1), "Tin nhắn đã xoá");
  assert.equal(previewText(msg(1, 1, { kind: "place", card: { place: { name: "Ốc Oanh" } } }), 1), "Bạn: 📍 Ốc Oanh");
  assert.equal(previewText(msg(1, null, { kind: "system", text: "An đã tạo nhóm" }), 1), "An đã tạo nhóm");
});

test("canDelete / canReport", () => {
  const group = { kind: "group", role: "member" };
  const owner = { kind: "group", role: "owner" };
  const direct = { kind: "direct", role: "member" };
  assert.equal(canDelete(msg(1, 1), group, 1), true);
  assert.equal(canDelete(msg(1, 2), group, 1), false);
  assert.equal(canDelete(msg(1, 2), owner, 1), true);
  assert.equal(canDelete(msg(1, 2), { ...direct, role: "owner" }, 1), false);
  assert.equal(canDelete(msg(1, null, { kind: "system" }), owner, 1), false);
  assert.equal(canDelete(msg(1, 1, { deleted: true }), owner, 1), false);
  assert.equal(canReport(msg(1, 2), 1), true);
  assert.equal(canReport(msg(1, 1), 1), false);
  assert.equal(canReport(msg(1, null, { kind: "system" }), 1), false);
  assert.equal(canReport(msg(1, 0), 1), false); // người dùng đã xoá tài khoản
});

test("link mời nhóm", () => {
  assert.equal(joinUrl("https://x.app/", "abcdefghijkl"), "https://x.app/g/abcdefghijkl");
  assert.equal(parseGroupPath("/g/abcdefghijkl"), "abcdefghijkl");
  assert.equal(parseGroupPath("/g/abcdefghijkl/"), "abcdefghijkl");
  assert.equal(parseGroupPath("/g/ngan"), null);
  assert.equal(parseGroupPath("/l/abcdefghijkl"), null);
  assert.equal(parseGroupPath(undefined), null);
});

test("notMembers / sendablePlaces", () => {
  assert.deepEqual(notMembers([{ id: 1 }, { id: 2 }], [{ id: 2 }]).map((f) => f.id), [1]);
  const entries = [{ place: { address: "1 A" } }, { place: { resolved_address: "2 B" } }, { place: { address: "  " } }, { place: {} }];
  assert.equal(sendablePlaces(entries).length, 2);
});
