import json

SYSTEM = """Bạn trích xuất thông tin QUÁN ĂN từ một video review ẩm thực trên mạng xã hội Việt Nam.
Chỉ trả về MỘT object JSON đúng schema sau, không thêm chữ nào khác:
{
  "places": [
    {
      "name": string|null,            // tên quán, đúng như biển hiệu / caption
      "address": string|null,         // số nhà, tên đường nếu có
      "district": string|null,        // quận/huyện, ví dụ "Quận 4", "Thủ Đức"
      "city": string|null,            // ví dụ "TP.HCM", "Hà Nội"
      "dishes": [string],             // món được nhắc tới
      "price_range": string|null,     // CHỈ khoảng giá ngắn gọn, ví dụ "30k-60k" hoặc "từ 35k"; không viết câu
      "category": string|null,        // MỘT trong: cafe, trà sữa, quán ăn, nhà hàng, ăn vặt, lẩu nướng, bar, tiệm bánh
      "vibe_tags": [string],          // 0-5 tag phong cách/không gian, ví dụ "sân vườn", "cây xanh", "view đẹp",
                                      // "yên tĩnh", "bình dân", "sang trọng", "vỉa hè", "máy lạnh", "rooftop"
      "price_min": number|null,       // giá thấp nhất / người, đơn vị VND (vd 25000), null nếu không rõ
      "price_max": number|null,       // giá cao nhất / người, VND
      "opening_hours": string|null,   // ngắn gọn, ví dụ "6h-22h"
      "review": string|null,          // 1-2 câu tóm tắt nhận xét của người review
      "timestamps": [string],         // mốc mm:ss trong video nếu biết
      "evidence": ["caption"|"speech"|"onscreen"],  // thông tin lấy từ nguồn nào
      "confidence": number            // 0..1, độ chắc chắn tên + vị trí quán là đúng
    }
  ],
  "may_have_more_places": boolean     // true nếu video có thể nói về nhiều quán hơn số đã liệt kê (vd "top 5")
}
Quy tắc:
- Không bịa. Thiếu thông tin thì để null và hạ confidence.
- TRANSCRIPT có thể sai hoặc bị bịa khi video chỉ có nhạc nền (vd "Hãy subscribe cho kênh"). Chỉ tin thông tin
  từ transcript khi nó hợp lý và không mâu thuẫn với caption / hình ảnh.
- Hashtag như #quan4 #saigon gợi ý quận/thành phố.
- Không có quán nào thì trả "places": []."""


def build_user_text(meta: dict, transcript: str | None, has_video: bool) -> str:
    parts = ["## METADATA", json.dumps(
        {k: meta.get(k) for k in ("platform", "title", "description", "tags", "location", "uploader")},
        ensure_ascii=False, indent=1)]
    if transcript is not None:
        parts += ["## TRANSCRIPT (có thể sai)", transcript or "(không có lời nói)"]
    if has_video:
        parts.append("## VIDEO đính kèm: đọc biển hiệu, chữ trên màn hình, menu, giá.")
    return "\n".join(parts)
