# Sao lưu lúc đang bán hàng có làm khách chậm không? (đo trên EC2)

## Trả lời ngắn

- **Có, nhưng ít.** p99 từ 1,9 lên khoảng 7 ms (gấp 3,9 lần), tức chậm thêm khoảng 5 ms.
- **Chỉ đặt `CPUWeight` thì chưa đủ để dưới 3 ms:** `CPUWeight=1` đưa p99 về 3,09 ms, sao lưu không chậm đi.
- **Muốn dưới 3 ms phải chuyển thêm tiến trình PostgreSQL** của `pg_dump` sang nhóm sao lưu (2,08 ms ở 800 request/giây, 2,79 ms ở 600; đo lại ở mục thêm cache được 2,94, sát mốc).
- **Thêm cache sản phẩm không đủ:** đơn hàng vẫn chậm như cũ khi đang sao lưu.
- **Kết quả khác bản đo trên WSL** ở một điểm lớn: nén nhẹ không còn làm khách chậm hàng chục lần.

p99 là mức mà 99% request nhanh hơn.

## Cách đo

| | |
|---|---|
| Máy chủ | EC2 `c7g.large` (2 vCPU, 4 GB, đĩa gp3 20 GB): shop + PostgreSQL 18.7 + sao lưu |
| Khách giả | Một EC2 `c7g.large` khác, k6 2.4.0, gọi qua mạng nội bộ |
| Tải | 800 request/giây cho 80 lần chính; 600 cho phần tìm `x` và phần RAM |
| Dữ liệu | Nạp khoảng 3 triệu đơn |
| Sao lưu | 2 luồng `pg_dump`, chạy suốt mỗi lần đo |
| Mỗi lần | 60 giây; 80 + 24 + 18 + 12 đo thêm + 24 thử cache = 158 lần, không bỏ lần nào |

**Mốc:** khách bị coi là chậm khi p99 từ 3 ms trở lên (mục 1–3 xét p99 chung; mục 4–5 xét p99 đơn hàng).

## 1. `gzip` mặc định, đổi `CPUWeight` (mỗi dòng 10 lần)

| Cấu hình | p99 trung vị (thấp nhất – cao nhất), ms | Số lần từ 3 ms trở lên | Bản sao lưu/phút |
|---|---|---|---|
| Không sao lưu | 1,86 (1,85 – 1,88) | 0/10 | — |
| `CPUWeight=100` | 7,19 (6,99 – 7,43) | 10/10 | 23,6 |
| `CPUWeight=50` | 4,36 (4,28 – 4,51) | 10/10 | 23,6 |
| `CPUWeight=10` | 3,17 (3,01 – 3,41) | 10/10 | 23,6 |
| `CPUWeight=1` | 3,09 (2,93 – 3,35) | 7/10 | 23,6 |

## 2. Đổi cách nén, `CPUWeight=100` (mỗi dòng 5 lần)

| Cách nén | p99 trung vị, ms | Số lần từ 3 ms trở lên | CPU nhóm shop, giây | CPU nhóm sao lưu, giây | Bản/phút |
|---|---|---|---|---|---|
| Không nén | 3,64 | 5/5 | 92 | 30 | 42 |
| `gzip -1` | 6,57 | 5/5 | 68 | 54 | 30 |
| `gzip` | 7,06 | 5/5 | 53 | 69 | 22 |

## 3. Vì sao hạ `CPUWeight` chưa hết (`gzip -1`, mỗi dòng 5 lần)

| Cấu hình | p99 trung vị, ms | Thời gian shop phải chờ CPU | Bản/phút |
|---|---|---|---|
| `CPUWeight=100` | 6,59 | 70% | 30 |
| `CPUWeight=1` | 3,03 | 21% | 32 |
| `CPUWeight=1` + chuyển tiến trình PostgreSQL của `pg_dump` sang nhóm sao lưu | **2,08** | 8% | 32 |

- Việc đọc bảng cho sao lưu do một tiến trình PostgreSQL làm, và nó nằm trong **nhóm shop**, nên `CPUWeight` của sao lưu không chạm tới.
- Khi chuyển nó đi, CPU nhóm shop giảm từ 67 xuống 25 giây: phần này là **hơn nửa** tổng CPU của nhóm shop lúc đang sao lưu.
- Chuyển xong thì p99 gần về mốc (2,08 so với 1,86).

## 4. Tìm `x` (`CPUWeight` của sao lưu) để đơn hàng vẫn dưới 3 ms

600 request/giây, `gzip -1`, mỗi mức 4 lần.

| `x` | p99 đơn hàng trung vị (thấp nhất – cao nhất), ms | Số lần dưới 3 ms | Bản/phút |
|---|---|---|---|
| Không sao lưu | 1,9 (1,9 – 1,9) | 4/4 | — |
| 1 | 3,8 (3,7 – 3,9) | 0/4 | 33 |
| 10 | 4,2 (4,1 – 4,2) | 0/4 | 33 |
| 100 | 7,6 (7,5 – 8,0) | 0/4 | 31 |
| 1.000 | 5,2 (4,6 – 6,6) | 0/4 | 28 |
| 10.000 | 6,2 (4,6 – 31,2) | 0/4 | 28 |

- **Không có `x` nào đạt.** Thấp nhất là `x` = 1 với 3,8 ms. Chỉ chỉnh `CPUWeight` là không đủ.
- Tăng `x` không làm sao lưu nhanh hơn, nên vẫn nên để `x` = 1.
- Chưa rõ vì sao 1.000 và 10.000 lại thấp hơn 100.

### Đo thêm: chuyển tiến trình PostgreSQL thì xuống được dưới 3 ms

600 request/giây, `gzip -1`, mỗi cấu hình 4 lần, thứ tự xáo trộn. Luật chốt trước khi chạy: đạt khi cả 4 lần p99 đơn hàng dưới 3 ms.

| Cấu hình | p99 đơn hàng trung vị (thấp nhất – cao nhất), ms | Số lần dưới 3 ms | Bản sao lưu/phút |
|---|---|---|---|
| Không sao lưu | 1,94 (1,92 – 1,97) | 4/4 | — |
| `CPUWeight=1` | 4,29 (4,21 – 4,34) | 0/4 | 31,4 |
| `CPUWeight=1` + chuyển tiến trình PostgreSQL | **2,79** (2,75 – 2,88) | **4/4** | 29,5 |

- **Đạt.** Đơn hàng nhanh hơn khoảng 1,5 ms so với chỉ đặt `CPUWeight=1`.
- **Cái giá:** sao lưu chậm đi khoảng 6% (31,4 xuống 29,5 bản/phút).
- Số gốc: `ec2/ket-qua/x_move_600.csv`, script `ec2/move_x.py`.

## 5. RAM thiếu thì sao?

600 request/giây, `gzip -1`, sao lưu ghi ra file thật, mỗi mức 3 lần. Cả 6 khối đều sạch.

| RAM cho shop + sao lưu | `x` | p99 đơn hàng, ms | Đọc đĩa trong 60 giây, MB | Số lần chạm trần | Thời gian chờ đĩa |
|---|---|---|---|---|---|
| 768 MB | không sao lưu | 1,89 | 18 | 0 | 2,6% |
| 768 MB | 1 | 4,28 | 17 | 0 | 2,1% |
| 768 MB | 100 | 6,90 | 186 | 0 | 2,7% |
| 256 MB | không sao lưu | 1,90 | 35 | 23 | 4,6% |
| 256 MB | 1 | 3,94 | 2.010 | 16.061 | 11,8% |
| 256 MB | 100 | 6,84 | 1.569 | 14.643 | 11,6% |

- **Ép RAM thì đĩa làm việc nhiều hơn hẳn, nhưng đơn hàng không chậm thêm.** Đọc đĩa tăng từ vài chục MB lên khoảng 2 GB.
- p99 của toàn bộ request nhích lên khoảng 0,5 ms; p99 đơn hàng không đổi rõ.
- Lý do có thể là 2 GB trong 60 giây (khoảng 35 MB/s) còn thấp so với sức của đĩa. Đây là suy đoán: chưa ép đến lúc đĩa bị đầy tải.

## 6. Thêm cache thì sao?

600 request/giây, `gzip -1`, mỗi dòng 4 lần, thứ tự xáo trộn. Shop nạp sẵn cả 10.000 sản phẩm vào bộ nhớ (trường hợp có lợi nhất cho cache). Luật chốt trước khi chạy: cache được coi là đủ khi cả 4 lần `CPUWeight=1` có cache đều dưới 3 ms.

| Cấu hình | p99 đơn hàng không cache, ms | Dưới 3 ms | p99 đơn hàng có cache, ms | Dưới 3 ms |
|---|---|---|---|---|
| Không sao lưu | 2,02 (2,01 – 2,04) | 4/4 | 2,01 (1,99 – 2,02) | 4/4 |
| `CPUWeight=1` | 4,21 (4,18 – 4,26) | 0/4 | 4,28 (4,21 – 4,30) | 0/4 |
| `CPUWeight=1` + chuyển tiến trình | 2,94 (2,82 – 3,02) | 3/4 | 2,99 (2,95 – 3,05) | 3/4 |

- **Cache không đủ.** Vì sao: cache chỉ bỏ được việc đọc sản phẩm. Đặt hàng vẫn phải ghi vào cơ sở dữ liệu, và tiến trình đọc bảng cho sao lưu vẫn nằm trong nhóm shop. Số đo khớp với cách giải thích này, nhưng nguyên nhân chưa được đo trực tiếp.
- **Cache có tiết kiệm CPU:** không sao lưu thì CPU nhóm shop giảm từ 14 xuống 7 giây mỗi lần đo.
- **Chuyển tiến trình ở 600 chỉ sát mốc:** lần này đạt 3/4, khác với 4/4 ở mục 4.
- Mới thử cache trong tiến trình shop, chưa thử Redis.
- Số gốc: `ec2/ket-qua/x_cache_600.csv`, script `ec2/cache_x.py` (bật bằng `SHOP_CACHE=1` trong `shop.py`).

## So với bản đo trên WSL

Không gộp số vì hai máy khác nhau.

| | WSL | EC2 |
|---|---|---|
| Mốc p99 | 2,02 ms | 1,86 ms |
| `gzip`, `CPUWeight=100` | 3,97 ms | 7,19 ms |
| `gzip -1`, `CPUWeight=100` | **82 – 94 ms** | **6,6 ms** |
| `gzip -1`, `CPUWeight=1` | 3,72 ms | 3,03 ms |
| Thêm bước chuyển tiến trình PostgreSQL | 2,75 ms | 2,08 ms |
| Độ dao động giữa các lần | Rất lớn | Rất nhỏ |

**Giống nhau (tin được hơn):** hạ `CPUWeight` giúp mà không làm sao lưu chậm đi; chuyển tiến trình PostgreSQL giúp thêm.

**Khác nhau:** "nén nhẹ làm khách chậm hơn 40 lần" **chỉ xảy ra trên WSL**, không được dùng làm kết luận chung. Mình chưa biết nguyên nhân; một khả năng là 2 nhân ghim trên WSL không phải 2 nhân thật, nhưng chưa kiểm tra.

## Giới hạn

- Chỉ một loại máy, một cỡ dữ liệu, 2 luồng sao lưu.
- Phần tìm `x` và RAM chỉ đo ở 600 request/giây.
- Phần 3 được thiết kế sau khi xem kết quả trên WSL.
- Mốc 3 ms được chọn sau khi đã có số liệu, thay cho các mốc đặt trước khi đo (gấp đôi p99 không sao lưu, và 300 ms).
- Khách giả đặt hàng thật nên dữ liệu lớn dần trong lúc đo.

## Số gốc

`ec2/ket-qua/`: `results.csv` (80 lần), `x_A_600.csv` (24), `ram.csv` (18), `x_move_600.csv` (12), `x_cache_600.csv` (24), `run_all.log`. Tính lại bảng: `python ec2/summarize_ec2.py`.
