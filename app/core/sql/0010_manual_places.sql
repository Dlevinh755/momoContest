-- Quán không có video: người dùng thêm tại chỗ (GPS / địa chỉ gõ tay) hoặc dán link Google Maps của một quán.
-- Dữ liệu do người dùng cung cấp, KHÔNG phải kết quả AI trích xuất nên không nằm trong jobs.
--   data    JSON {name, address, lat, lon, note, source_url, address_source: 'user' | 'osm'}
--   origin  'manual' (thêm tại chỗ) | 'maps_link' (từ link Google Maps) | 'copied' (lưu từ quán người khác chia sẻ)
CREATE TABLE user_place_manual (
    user_place_id INTEGER PRIMARY KEY REFERENCES user_places(id),
    data TEXT NOT NULL,
    origin TEXT NOT NULL,
    from_user_id INTEGER,
    created_at TEXT NOT NULL
);
