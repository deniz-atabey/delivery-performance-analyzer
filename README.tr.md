# Delivery Performance Analyzer

[English](README.md) · **Türkçe**

**Sipariş dosyanızı (CSV ya da Excel) yükleyin; bir dakikadan kısa sürede zamanında teslim panosu, sade cümlelerle bulgular ve PDF rapor alın.**

**Canlı uygulama:** [delivery-performance-analyzer.streamlit.app](https://delivery-performance-analyzer.streamlit.app/) · **Örnek rapor:** [docs/sample_report_olist.pdf](docs/sample_report_olist.pdf)

> Uygulama arayüzü ve PDF rapor İngilizcedir. Türkçe dosyalar (başlıklar, tarihler, ondalıklar, karakterler) sorunsuz okunur.

![Bulgular ve KPI'lar](docs/dashboard_findings.png)

Çoğu mağaza zamanında teslim oranını bilir. Ama geç bir siparişin **kendisine neye mal olduğunu**, sözünün **nerede** tutmadığını ve **neden** tutmadığını bilen azdır. Bu araç, sipariş numarası ve üç tarih sütunu olan her dosyadan bu üç soruyu yanıtlar ve yanıtı yalnızca grafikle değil, cümleyle anlatır.

## Ne yapar

1. **Gerçek hayattaki dağınık dosyaları okur.** CSV ya da Excel (.xlsx) dosyası alır; Excel'de siparişlerin olduğu sayfayı kendisi seçer. CSV'de virgül, noktalı virgül ya da tab ayracını; UTF-8 ya da Windows-Türkçe kodlamayı kendisi bulur. `2024-03-15`, `15.03.2024 14:30`, `03/15/2024`, `12 Temmuz 2024` gibi tarihleri ve Excel seri sayılarını okur; `4,5` gibi virgüllü ondalıkları kabul eder.
2. **Sütunlarınızı otomatik eşleştirir.** `Sipariş Tarihi`, `Tahmini Teslim Tarihi`, `Kargo Firması` gibi Türkçe, İngilizce ve Olist başlıklarını tanır; her eşleşmeyi düzeltebilirsiniz.
3. **Temizler ve açıklar.** Teslim edilmemiş siparişler, tekrar eden satırlar ve mantıksız tarihler analiz dışında bırakılır; her biri nedeniyle birlikte sayılır.
4. **Hikâyeyi yazar.** Sayılarla desteklenmiş bulgular ve önerilen bir aksiyon üretir; yalnızca verinizin gerçekten desteklediği bulguları gösterir.
5. **Nerede ve ne zaman olduğunu gösterir.** Gecikme dağılımı, gecikmenin yorum puanına maliyeti, haftalık ya da aylık trend; bölge, satıcı/kargo firması ve kategori kırılımları.
6. **Dışa aktarır.** Yöneticiler için 3 sayfalık PDF rapor ve temizlenmiş veriyi CSV olarak indirebilirsiniz.

| Grafikler | Kırılım |
| --- | --- |
| ![Grafikler](docs/dashboard_charts.png) | ![Kırılım](docs/dashboard_breakdown.png) |

## Kendi verinizle kullanın

Her satır bir sipariş. Yalnızca ilk dört sütun zorunludur; her opsiyonel sütun panoda ve raporda yeni bir bölüm açar.

| Sütun | Zorunlu | Anlamı | Açtığı bölüm |
| --- | --- | --- | --- |
| `order_id` | evet | Tekil sipariş numarası | |
| `order_date` | evet | Siparişin verildiği tarih | |
| `promised_date` | evet | Müşteriye söz verilen teslim tarihi | |
| `delivered_date` | evet | Gerçek teslim tarihi (boş = henüz teslim edilmedi) | |
| `region` | hayır | İl, eyalet ya da şehir | Bölge kırılımı ve filtresi |
| `review_score` | hayır | Müşteri puanı, 1-5 | Gecikmenin puana maliyeti |
| `category` | hayır | Ürün kategorisi | Kategori kırılımı |
| `seller_id` | hayır | Satıcı, depo ya da kargo firması | Satıcı/kargo kırılımı |

Sütunlarınızın bu adları taşıması gerekmez: uygulama her alan için bir eşleşme önerir. Excel dosyaları olduğu gibi yüklenebilir: gerçek Excel tarih hücreleri doğrudan okunur, sayfayı yan menüden değiştirebilirsiniz. Dosyayı elle hazırlıyorsanız [boş şablondan](data/sample/template.csv) başlayabilirsiniz. Dosya yalnızca oturumunuz süresince bellekte işlenir, saklanmaz.

![Türkçe bir Excel dosyasında sütun eşleştirme](docs/upload_column_matching.png)
<sub>İki sayfalı Türkçe bir Excel dosyasında sütun eşleştirme (sentetik test dosyası).</sub>

## Vaka çalışması: Olist verisi ne gösteriyor

Demo, Brezilyalı pazaryeri [Olist](https://www.kaggle.com/datasets/olistbr/brazilian-ecommerce)'in yaklaşık 96.000 teslim edilmiş siparişini kullanır (2016-2018). Analizin tamamı [notebooks/02_olist_case_study.ipynb](notebooks/02_olist_case_study.ipynb) dosyasında.

**1. Geç bir sipariş yaklaşık 2 yıldıza mal oluyor.** Geç siparişlerin ortalama puanı **2,27**, zamanında gelenlerinki **4,29**. Geç siparişler teslimatların yalnızca **%6,8**'i, ama tüm 1-2 yıldızlı yorumların **%32,5**'ini oluşturuyor.

**2. Geç oranını mesafe değil, verilen söz açıklıyor.** Eyaletlerin geç oranı **%2,8** ile **%21,4** arasında değişiyor. Bu oran teslim süresinden (r = **+0,32**) çok daha güçlü biçimde *söz payını* (söz verilen süre eksi gerçek teslim süresi; r = **−0,68**) izliyor. Alagoas ve Amazonas'a teslimat aşağı yukarı aynı sürüyor; ama Alagoas'taki müşterilere 46 yerine 33 gün söz verildiği için orada geç kalma **neredeyse 8 kat** daha sık.

**3. Gecikme dalgalar hâlinde geliyor, çünkü sözler uyum sağlamıyor.** Haftalık geç oranı **%0,4** ile **%26,3** arasında değişti. Şubat-Mart 2018'de teslimatlar yaklaşık 5 gün yavaşladı, verilen sözler ise olduğu yerde kaldı.

![Gecikmeye göre yorum puanı](notebooks/figures/01_review_by_delay.png)

## PDF rapor

| Sayfa 1: KPI'lar ve bulgular | Sayfa 2: gecikme, puanlar, trend | Sayfa 3: gecikmenin olduğu yerler |
| --- | --- | --- |
| ![](docs/report_page1.png) | ![](docs/report_page2.png) | ![](docs/report_page3.png) |

## Sayılar nasıl hesaplanıyor

- **Geç:** söz verilen tarihten sonra teslim, takvim günü olarak. Söz verilen gün gelen sipariş zamanında sayılır.
- **Söz payı:** söz verilen süre eksi gerçek teslim süresi. Payı küçük olan, yavaş bir haftayı kaldıramaz.
- **Trend:** tipik haftada 30 veya daha fazla sipariş varsa haftalık, yoksa aylık. Dosyanın sonunda kesik görünen dönemler ve baştaki tek başına kalmış dönemler dışarıda bırakılır.
- **Sıralamalar:** 30'dan az siparişi olan gruplar listelenir ama sıralanmaz.
- **"Gecikmenin yoğunlaştığı yer":** genel orana göre beklenenden en çok fazla geç siparişi olan grup. Yalnızca bu grubun oranı genel oranın en az 1,3 katıysa ve tüm geç siparişlerin en az %2'sini oluşturuyorsa gösterilir.

## Yerelde çalıştırma

```bash
git clone https://github.com/deniz-atabey/delivery-performance-analyzer.git
cd delivery-performance-analyzer
python -m venv .venv
.venv\Scripts\activate            # macOS/Linux: source .venv/bin/activate
pip install -r requirements.txt
streamlit run app.py
```

Testler ve notebook'lar için `pip install -r requirements-dev.txt`, ardından `pytest` çalıştırın (83 test). Demo dosyasını yeniden üretmek için Olist CSV'lerini `data/raw/` klasörüne indirip `notebooks/01_prepare_olist.ipynb` dosyasını çalıştırın.

## Proje yapısı

```
app.py                 Streamlit uygulaması
core/schema.py         standart sütunlar + İngilizce/Türkçe başlık eşleşmeleri
core/loader.py         CSV/Excel okuma, sütun eşleştirme, tarih ayrıştırma, temizlik
core/metrics.py        tüm hesaplamalar (saf fonksiyonlar)
core/insights.py       sade cümleli bulgular (uygulama ve PDF ortak)
core/charts.py         Plotly grafikleri
core/report.py         PDF rapor (fpdf2 + matplotlib)
notebooks/             Olist hazırlığı ve vaka çalışması
tests/                 pytest testleri (metrikler, okuma, rapor, uygulama duman testi)
```

## Kullanılan teknolojiler

Python 3.11 · pandas · Streamlit · Plotly · matplotlib · fpdf2 · openpyxl · pytest

## Veri ve lisans

Kod: MIT ([LICENSE](LICENSE)). Demo dosyası `data/sample/olist_demo.csv`, [CC BY-NC-SA 4.0](https://creativecommons.org/licenses/by-nc-sa/4.0/) lisanslı [Brazilian E-Commerce Public Dataset by Olist](https://www.kaggle.com/datasets/olistbr/brazilian-ecommerce) verisinden türetilmiştir. Sipariş başına tek satır olacak şekilde yeniden düzenlenmiş olup aynı lisansla paylaşılır.
