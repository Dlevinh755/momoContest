import assert from "node:assert/strict";
import test from "node:test";
import {
  applyMessage, canDelete, canReport, joinUrl, markConversationRead, markDeleted, mergeMessages, notMembers,
  canClosePoll, draftUsed, withMyVote, hasMention, parseGroupPath, pollShares, pollStatus, previewText, sendablePlaces, sortConversations, totalUnread, sentLabel, withoutPlace,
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
  // quán thêm tại chỗ chỉ có vị trí vẫn chọn được; quán video không địa chỉ thì không
  const spot = { origin: "manual", place: {}, geo: { lat: 10.7, lon: 106.6, precision: "exact" } };
  assert.equal(sendablePlaces([spot, { place: {}, geo: { lat: 1, lon: 2 } }, { origin: "manual", place: {}, geo: null }]).length, 1);
});

test("hasMention nhận @MealMeal đúng cả từ", () => {
  assert.equal(hasMention("@MealMeal tối nay ăn gì?"), true);
  assert.equal(hasMention("ê @mealmeal, chọn giúp"), true);
  assert.equal(hasMention("alo@mealmeal"), true);
  assert.equal(hasMention("@mealmeal_x"), false);
  assert.equal(hasMention("@mealmealơi"), false);
  assert.equal(hasMention("mealmeal ơi"), false);
  assert.equal(hasMention(null), false);
});

test("previewText cho tin của MealMeal AI", () => {
  assert.equal(previewText({ kind: "bot", text: "Đi ốc nhé" }, 1), "MealMeal AI: Đi ốc nhé");
});

test("pollShares / pollStatus / canClosePoll / draftUsed", () => {
  assert.deepEqual(pollShares({ counts: [2, 1, 1] }), [50, 25, 25]);
  assert.deepEqual(pollShares({ counts: [0, 0] }), [0, 0]);
  const now = Date.parse("2026-12-03T10:00:00Z");
  const open = { status: "open", closes_at: null };
  assert.equal(pollStatus(open, now), "Đang mở");
  assert.equal(pollStatus({ ...open, closes_at: "2026-12-03T10:25:00Z" }, now), "Còn 25 phút");
  assert.equal(pollStatus({ ...open, closes_at: "2026-12-03T13:00:00Z" }, now), "Còn 3 giờ");
  assert.equal(pollStatus({ ...open, closes_at: "2026-12-05T10:00:00Z" }, now), "Còn 2 ngày");
  assert.equal(pollStatus({ ...open, closes_at: "2026-12-03T09:59:00Z" }, now), "Sắp đóng");
  assert.equal(pollStatus({ status: "closed", tie: true }, now), "Đã đóng · hoà");
  assert.equal(pollStatus({ status: "closed", tie: false }, now), "Đã đóng");
  const poll = { status: "open", created_by: 5 };
  assert.equal(canClosePoll(poll, { role: "member" }, 5), true);
  assert.equal(canClosePoll(poll, { role: "owner" }, 9), true);
  assert.equal(canClosePoll(poll, { role: "member" }, 9), false);
  assert.equal(canClosePoll({ ...poll, status: "closed" }, { role: "owner" }, 5), false);
  assert.equal(draftUsed({ id: 7 }, [{ draft_message_id: 7 }]), true);
  assert.equal(draftUsed({ id: 8 }, [{ draft_message_id: 7 }, { draft_message_id: null }]), false);
});

test("withMyVote suy ra phiếu của mình từ danh sách công khai", () => {
  const poll = { id: 1, my_vote: null, votes: [{ option_index: 2, user: { id: 7 } }, { option_index: 0, user: { id: 9 } }] };
  assert.equal(withMyVote(poll, 9).my_vote, 0);
  assert.equal(withMyVote(poll, 7).my_vote, 2);
  assert.equal(withMyVote(poll, 1).my_vote, null);
  assert.equal(poll.my_vote, null); // không sửa object gốc
});

test("sentLabel ghép người gửi và giờ gửi; withoutPlace bỏ đúng quán", () => {
  const now = new Date(2026, 2, 12, 20, 0);
  const today = new Date(2026, 2, 12, 18, 30).toISOString();
  const old = new Date(2026, 2, 3, 9, 5).toISOString();
  assert.match(sentLabel({ sent_by: "Anh", sent_at: today }, now), /^Anh gửi · hôm nay /);
  assert.match(sentLabel({ sent_by: "Anh", sent_at: old }, now), /^Anh gửi · 03\/03 /);
  assert.equal(sentLabel({ sent_by: null, sent_at: "hỏng" }, now), "");
  assert.deepEqual(withoutPlace([{ ref: 1 }, { ref: 2 }], 1), [{ ref: 2 }]);
});

test("mergeMessages thay tin cũ bằng bản cập nhật trạng thái link", () => {
  const before = [msg(1, 1, { links: [{ url: "u", status: "pending" }] })];
  const after = mergeMessages(before, [msg(1, 1, { links: [{ url: "u", status: "done", added: 2 }] })]);
  assert.equal(after.length, 1);
  assert.deepEqual(after[0].links, [{ url: "u", status: "done", added: 2 }]);
});
