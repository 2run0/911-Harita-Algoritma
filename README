# BMT-317: 911 Acil Durum Çağrı, Kaynak Atama ve Dinamik Rota Optimizasyon Simülatörü

Ankara/Yenimahalle gerçek yol ağı üzerinde çalışan, performans kritik algoritmaların sıfırdan **C** ile, görselleştirme ve simülasyon arayüzünün **Python (PyQt6)** ile geliştirildiği hibrit acil durum yönetim simülatörü.

## Sistem Mimarisi
- **C Çekirdeği (`c_core/`):** Tüm algoritmalar harici kütüphane olmadan sıfırdan C ile yazılır ve `engine.dll` olarak derlenir. Graf verisi Python'dan C'ye **CSR (Compressed Sparse Row)** formatında `ctypes` ile aktarılır.
- **Python Katmanı (`python_app/`):** PyQt6 masaüstü harita arayüzü, tick tabanlı sanal saat, araç durum makinesi (`MUSAIT`, `YOLDA`, `MUDAHALEDE`, `DONUSTE`) ve `matplotlib` benchmark grafikleri.
- **Veri (`data/`):** OpenStreetMap (OSMnx) ile tek seferlik çekilen `ankara_yenimahalle.json` offline harita verisi.

## 3 Kişilik İş Bölümü (Algoritma + Uygulama)

Her ekip üyesi kendi algoritma çiftinin **C implementasyonundan, Big-O analizinden, benchmark testlerinden ve rapor bölümünden** sorumludur:

| Üye | Algoritma Sorumluluğu (C + Benchmark + Rapor) | Python / Entegrasyon Payı | Branch |
| :--- | :--- | :--- | :--- |
| **Üye 1: Rota & Graf** | `c_core/pathfinding.c` — CSR graf, sıfırdan Min-Heap, **Dijkstra vs. A\*** (Haversine). 100–50.000 düğüm testleri. | Harita üzerinde canlı rota ve taranan düğüm görselleştirmesi (`map_viewer.py`). | `feat/c-pathfinding` |
| **Üye 2: Kaynak Atama** | `c_core/dispatch.c` — **Greedy vs. 0/1 Knapsack DP**. 20–1.000 eşzamanlı ihbar ve optimal çözüme uzaklık (%) analizi. | Tick tabanlı sanal saat, araç meşgullük döngüsü ve ihbar kuyruğu (`simulation.py`). | `feat/c-dispatch` |
| **Üye 3: Önceliklendirme** | `c_core/sorting.c` — **Merge Sort vs. Heap Sort**. 100–50.000 ihbar süre/bellek benchmark'ı ve grafik üretimi. | `c_bridge.py` (`ctypes` köprüsü), PyQt6 kontrol/kıyaslama paneli ve `engine.dll` derleme birleştirmesi. | `feat/c-sorting-ui` |

> **Ortak Sözleşme:** `c_core/engine.h` dosyasındaki fonksiyon imzaları ekipçe kilitlenir; herkes kendi `.c` dosyasını bu imzalara göre yazar.

## Kurulum ve Çalıştırma
```bash
# 1. Python bağımlılıkları
pip install PyQt6 matplotlib

# 2. C motorunu derleme (MinGW gcc gerektirir)
gcc -O3 -shared -o c_core/engine.dll c_core/pathfinding.c c_core/sorting.c c_core/dispatch.c -lm

# 3. Uygulamayı başlatma
python python_app/map_viewer.py
