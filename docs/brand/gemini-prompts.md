# Prompt tạo ảnh cho giao diện mới (Gemini)

Phong cách đích: đồ hoạ phẳng, khối hình học đậm, bảng màu kem / đen / cam-đỏ / xanh rêu, giống bộ nhận diện in ấn hiện đại (tag hành lý cam-đỏ, chữ đen nặng). Prompt viết bằng tiếng Anh vì mô hình ảnh hiểu tốt hơn; phần hướng dẫn bằng tiếng Việt.

## Cách làm (áp dụng cho mọi nhóm)
1. **Dán khối "Phong cách chung" bên dưới vào đầu MỖI prompt.**
2. Tạo từng ảnh một, tỉ lệ **1:1**, đòi kích thước **1024 × 1024**. Ảnh đầu tiên ưng ý thì **đính kèm lại làm ảnh tham chiếu** cho các ảnh sau để cả bộ đồng nhất.
3. Với nhân vật mèo và avatar: **đính kèm ảnh hiện có** (đường dẫn ở từng nhóm) làm tham chiếu nhân vật.
4. Lưu PNG, đặt tên theo bảng. Gửi lại cho mình: mình cắt nền, đổi kích thước, chuyển webp và thay vào `frontend/public/img/`, nên **không cần** Gemini xoá nền hay bo góc.
5. Gemini hay vẽ sai chữ: **mọi prompt đều cấm chữ trong ảnh**.

## Phong cách chung (dán vào đầu mọi prompt)
```
Flat vector illustration in a bold modern print-identity style. Simple geometric shapes, clean sharp edges, no outlines, no gradients, no shadows, no textures, no 3D, no text, no letters, no logos. Strict limited palette: vermilion orange #F04E16, black #000000, warm cream #F2EEE6, white #FFFFFF, deep moss green #1F4D2E. You may use lighter or darker tints of these colors, but no other hues. High contrast, centered composition, generous margin around the subject. Square 1:1, 1024x1024.
```

---

## Nhóm A. Ảnh mặc định theo loại quán (8 ảnh) , ưu tiên cao
Dùng làm ảnh vuông bên trái mỗi thẻ quán khi chưa có ảnh video. Nền **tràn đầy một màu**, KHÔNG bo góc (app tự bo). Đồ vật nằm giữa, chiếm khoảng 60% khung.

Mẫu prompt: `[Phong cách chung] + Subject: ... Background: solid ... full-bleed, no border, no rounded corners.`

| File | Prompt phần Subject / Background |
|---|---|
| `place-quanan.png` | Subject: a steaming bowl of Vietnamese phở seen from a three-quarter top angle: black bowl, cream broth, white noodles, a few vermilion beef slices, small moss-green herb leaves, one lime wedge, two black chopsticks resting on the rim, three simple curved steam lines. Background: solid vermilion #F04E16. |
| `place-cafe.png` | Subject: Vietnamese iced coffee served with a metal phin drip filter on top of a tall glass: cream-white glass, black coffee, ice cubes as soft cream squares, phin filter in cream with a black lid, one drip falling. Background: solid deep moss green #1F4D2E. |
| `place-trasua.png` | Subject: a bubble tea cup with a dome lid and a straw: white cup, vermilion milk tea, black tapioca pearls at the bottom as circles, a black straw. Background: solid cream tint #E3DDD1. |
| `place-nhahang.png` | Subject: a silver serving cloche (dome) with a small handle, fork on the left and knife on the right on the table line: cream-white cloche with a simple highlight shape, black cutlery. Background: solid black #000000. |
| `place-anvat.png` | Subject: Vietnamese street snacks on a black board: two fresh spring rolls (white rice paper, vermilion shrimp, moss-green herbs visible through the wrapper), two crispy fried rolls in cream, and a small black dipping-sauce bowl with vermilion sauce. Background: solid cream tint #E3DDD1. |
| `place-launuong.png` | Subject: a Vietnamese hot pot seen from above: black round pot with two handles, cream broth, vermilion meat slices arranged in a circle, moss-green vegetables, a cream-and-black bamboo skewer lying diagonally across the bottom corner. Background: solid deep moss green #1F4D2E. |
| `place-bar.png` | Subject: a cocktail in a martini glass with a moss-green lime wheel on the rim and a thin string of small cream light bulbs curving across the top: white glass, vermilion drink, black stem accents. Background: solid black #000000. |
| `place-tiembanh.png` | Subject: a Vietnamese bánh mì baguette and a croissant leaning out of a cream paper bag: cream bread with vermilion crust shading shapes, a moss-green herb detail in the sandwich, black minimal fold lines on the bag. Background: solid vermilion #F04E16. |

Phân bổ màu nền: cam-đỏ (quán ăn, tiệm bánh), xanh rêu (cafe, lẩu nướng), đen (nhà hàng, bar), kem đậm (trà sữa, ăn vặt). Cả bộ nhìn cạnh nhau phải hài hoà, không có hai ảnh liền nhau cùng nền.

---

## Nhóm B. Mèo cho màn hình trống (7 tư thế)
Tham chiếu nhân vật: đính kèm `frontend/public/img/cat-eating.webp` (và `cat-friends.webp` cho tư thế hai mèo). Nền **kem phẳng #F2EEE6** để mình cắt nền; ảnh có thể để mèo hơi nhỏ trong khung.

Khối nhân vật (dán sau Phong cách chung, giữ nguyên cho cả 7 ảnh):
```
Character: the MealMeal cat mascot, identical to the attached reference but redrawn in the new palette. A wide, slightly squared cat HEAD only (no body, no neck): flat vermilion #F04E16 fill, two sharp triangular ears, two small black oval eyes, a tiny black "w"-shaped mouth, and a pair of black chopsticks floating above the head at a slight angle. Same proportions and charm as the reference.
Background: plain solid cream #F2EEE6, nothing else behind the character.
```

| File | Tư thế (thêm vào cuối prompt) |
|---|---|
| `cat-eating.png` | Eyes closed in happy arcs, blushing, holding up a black bowl of noodles under the chin with three curved steam lines rising. |
| `cat-happy.png` | Eyes as happy arcs, both small paws raised up at the sides in celebration, a few cream and black confetti pieces around. |
| `cat-sad.png` | Droopy ears, worried eyebrows, a small sweat drop on the forehead, an empty black bowl held below. |
| `cat-wait.png` | Curious look, holding a large round magnifying glass (black rim, cream lens) on the right side, one small sparkle. |
| `cat-explore.png` | Looking sideways with a small black compass held on the right, needle in vermilion. |
| `cat-chat.png` | Small cat on the left, a round cream speech bubble on the right containing only a simple black fork and spoon icon (no letters). |
| `cat-friends.png` | TWO cat heads side by side, slightly overlapping: the vermilion one from the reference and a second one in solid black with cream eyes and mouth; tiny cream spark lines between them. |

---

## Nhóm C. Avatar mặc định (8 ảnh)
Tham chiếu: đính kèm `frontend/public/img/avatar-1.webp` … `avatar-8.webp` (động vật đội món ăn). Giữ **nguyên con vật và món đội đầu**, chỉ đổi phong cách. Chân dung vuông, nền **tràn một màu** (app tự cắt tròn), mặt chiếm khoảng 70% khung, chỉ dùng bảng màu (con vật hai-ba màu phẳng).

| File | Con vật + món đội | Nền |
|---|---|---|
| `avatar-1.png` | orange tabby cat with a white chef hat | cream tint #E3DDD1 |
| `avatar-2.png` | shiba dog, laughing, with a tangle of noodles on its head | vermilion #F04E16 |
| `avatar-3.png` | white rabbit with two black chopsticks tucked between its ears | deep moss #1F4D2E |
| `avatar-4.png` | brown (use black and cream) bear with a small ramen bowl on its head | cream tint #E3DDD1 |
| `avatar-5.png` | panda (black and white) with a bubble tea cup balanced on its head | vermilion #F04E16 |
| `avatar-6.png` | fox (vermilion and cream) with a steamed dumpling on its head | black #000000 |
| `avatar-7.png` | yellow duck rendered in cream with a vermilion beak, a red tomato on its head | deep moss #1F4D2E |
| `avatar-8.png` | frog (moss green and cream) with a leaf on its head | cream tint #E3DDD1 |

---

## Nhóm D. Biểu tượng ứng dụng và ảnh chia sẻ link , mình tự làm bằng code
Gemini vẽ chữ sai nên hai thứ này có chữ ("M", "Meal Meal") mình dựng bằng SVG để chuẩn font và đúng tag:
- Biểu tượng ứng dụng: `favicon.svg`, `icon-192.png`, `icon-512.png`, `icon-maskable-512.png` (tấm tag cam-đỏ có khuyết tròn, lỗ tròn và chữ đen).
- Ảnh xem trước khi chia sẻ link: `img/og-share.png` (1200 × 630).

Nếu vẫn muốn thử bằng Gemini, prompt tham khảo (kiểm tra kỹ chữ "M"):
```
[Phong cách chung] App icon. A luggage-tag shape in vermilion #F04E16 on a solid cream #F2EEE6 background: rounded top corners, a semicircular notch cut out of the top-center edge so the cream background shows through, a small cream circular punch-hole in the upper right, two thin black horizontal rules, and one single huge heavy black geometric sans-serif capital letter M between the rules. Nothing else.
```
