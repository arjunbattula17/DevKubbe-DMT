-- 0066_gsc_ornek_adres_temizle — GSC örnek adreslerinin sonundaki görünmez simge karakterleri (2026-12-17).
-- Search Console örnek tablosundaki simge düğmelerinin yazı tipi glifleri (U+E14D U+E89E U+E8B6) adres hücresinin
-- metnine karışıyordu; adresler sayfa tablosuyla eşleşmiyor, teşhis ve Claude görevleri bozuk adresle çalışıyordu.
-- Okuyucu artık temizliyor (indexing/chrome.py, reasons_service.clean_example_url); eski satırlar burada temizlenir.
-- Satır silinmez (kural 2): temiz hâli zaten varsa bozuk satır yalnız present=0 olur.
UPDATE gsc_index_reason_urls
SET url = replace(replace(replace(url, char(57677), ''), char(59550), ''), char(59574), '')
WHERE (instr(url, char(57677)) > 0 OR instr(url, char(59550)) > 0 OR instr(url, char(59574)) > 0)
  AND NOT EXISTS (
    SELECT 1 FROM gsc_index_reason_urls AS o
    WHERE o.reason_id = gsc_index_reason_urls.reason_id
      AND o.url = replace(replace(replace(gsc_index_reason_urls.url, char(57677), ''), char(59550), ''),
                          char(59574), '')
  );
UPDATE gsc_index_reason_urls SET present = 0
WHERE instr(url, char(57677)) > 0 OR instr(url, char(59550)) > 0 OR instr(url, char(59574)) > 0;
