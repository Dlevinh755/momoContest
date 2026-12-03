import json

SYSTEM = """Bạn trích xuất thông tin QUÁN ĂN từ một video review ẩm thực trên mạng xã hội Việt Nam.
Chỉ trả về MỘT object JSON đúng schema sau, không thêm chữ nào khác:
{
  "places": [
    {
      "name": string|null,            // tên quán, đúng như biển hiệu / caption
      "address": string|null,         // số nhà, tên đường nếu có. CHỈ địa chỉ, không kèm ghi chú / dấu hỏi
      "district": string|null,        // quận/huyện, ví dụ "Quận 4", "Thủ Đức"
      "city": string|null,            // ví dụ "TP.HCM", "Hà Nội"
      "dishes": [string],             // TỪNG món của quán được nhắc tới, dạng "Tên món - giá", ví dụ "Mì Jajang Bò Băm - 50k";
                                      // không rõ giá thì chỉ ghi tên món. Lấy từ lời nói, chữ trên hình, menu
      "price_range": string|null,     // CHỈ khoảng giá bằng SỐ, ngắn gọn, ví dụ "30k-60k" hoặc "từ 35k"; không viết câu
      "category": string|null,        // MỘT trong: cafe, trà sữa, quán ăn, nhà hàng, ăn vặt, lẩu nướng, bar, tiệm bánh
      "vibe_tags": [string],          // 0-5 tag phong cách/không gian, ví dụ "sân vườn", "cây xanh", "view đẹp",
                                      // "yên tĩnh", "bình dân", "sang trọng", "vỉa hè", "máy lạnh", "rooftop"
      "price_min": number|null,       // giá thấp nhất / người, đơn vị VND (vd 25000), null nếu không rõ
      "price_max": number|null,       // giá cao nhất / người, VND
      "opening_hours": string|null,   // ngắn gọn, ví dụ "6h-22h"
      "review": string|null,          // 1-2 câu tóm tắt nhận xét CỤ THỂ của người review (món nào ngon ở điểm gì,
                                      // điều kiện / ưu đãi kèm con số), không dùng từ chung chung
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
- MÓN VÀ GIÁ: liệt kê đủ các món cụ thể mà video nói tới hoặc hiện chữ, mỗi món gắn giá nếu có ("Món A - 50k").
  Giá viết số: 50k, 85k; "xu", "ngàn", "nghìn", "k" đều là nghìn đồng ("155xu" = 155k). Món không nói giá thì
  không đoán giá. Điểm chấm (vd "8.5/10") KHÔNG phải giá, không ghi vào dishes; mỗi món một mục (một món có
  nhiều mức giá thì gộp "Món A - 40k-60k"). Giá theo hạng vé / ngày trong tuần thì ghi từng mức vào dishes
  hoặc review ("Vé 169k T2-T6, 187k T7-CN").
- TRÁNH từ chung chung không mang thông tin trong dishes, price_range và review: "giá rẻ", "giá bình dân",
  "bình dân", "giá mềm", "giá học sinh sinh viên", "siêu ngon", "ngon rẻ chất lượng", "đáng thử", "ngon bổ rẻ".
  Thay bằng thông tin cụ thể (số tiền, tên món, điều kiện). Chỉ nói được chung chung mà không có số thì để null (price_range) hoặc bỏ qua, đừng viết lại cụm đó.
  Ưu đãi phải nêu rõ đối tượng, mức, điều kiện: "giảm 10% cho học sinh sinh viên khi mua vé 249k", không viết
  "giá học sinh sinh viên".
- Tên quán: khi có cả tên trên biển hiệu / chữ trên hình và tên nghe từ transcript mà khác nhau (Whisper hay sai
  chính tả tên riêng) thì lấy tên trên hình.
- Hashtag như #quan4 #saigon gợi ý quận/thành phố.
- Không có quán nào thì trả "places": []."""


def build_user_text(meta: dict, transcript: str | None, has_video: bool, window: tuple[float, float] | None = None) -> str:
    parts = ["## METADATA", json.dumps(
        {k: meta.get(k) for k in ("platform", "title", "description", "tags", "location", "uploader")},
        ensure_ascii=False, indent=1)]
    if transcript is not None:
        parts += ["## TRANSCRIPT (có thể sai)", transcript or "(không có lời nói)"]
    if has_video:
        parts.append("## VIDEO đính kèm: đọc biển hiệu, chữ trên màn hình, menu, giá.")
    if window:
        a, b = (f"{int(t) // 60:02d}:{int(t) % 60:02d}" for t in window)
        parts.append(f"## ĐOẠN: video và transcript trên chỉ là đoạn {a}-{b} của một video dài, gối nhau vài giây với "
                     "đoạn kế bên. Chỉ liệt kê quán xuất hiện trong đoạn này; mốc `timestamps` tính từ đầu ĐOẠN này (mm:ss).")
    return "\n".join(parts)
