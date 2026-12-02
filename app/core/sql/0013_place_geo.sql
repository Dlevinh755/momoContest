-- Vị trí ƯỚC LƯỢNG của quán từ video chưa có toạ độ (resolver tắt hoặc không khớp): tra địa chỉ bằng OSM để vẽ bản đồ.
-- Theo từng người và gắn với địa chỉ đã dùng (address_key): sửa địa chỉ thì kết quả cũ không còn áp dụng, tra lại được.
-- lat/lon NULL = đã thử nhưng OSM không tìm ra (không tự thử lại với cùng địa chỉ).
CREATE TABLE user_place_geo (
    user_place_id INTEGER PRIMARY KEY REFERENCES user_places(id),
    lat REAL,
    lon REAL,
    address_key TEXT NOT NULL,
    source TEXT NOT NULL DEFAULT 'osm',
    created_at TEXT NOT NULL
);
