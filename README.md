# trp — Türkçe→İngilizce prompt çevirici

`trp`, Türkçe yazdığın günlük prompt'ları **lokal ve ücretsiz** çeviriyle İngilizce'ye
çevirip OpenCode'a (veya herhangi bir LLM CLI'ına) hazır hâle getiren bir CLI aracıdır.

Asıl problemi: çeviri sırasında **kodun, dosya yollarının, komutların ve
identifier'ların bozulmaması**. Naif makine çevirisi `branch` → `dal`,
`session_move` → `session move` gibi hatalar yapar; `trp` bu segmentleri çeviri
sırasında placeholder'lara dönüştürür (`[[0]]`), çeviri bitince yerine geri koyar.

## Kurulum

Python 3.12 ve [uv](https://docs.astral.sh/uv/) gerekir.

```bash
uv sync                      # bağımlılıklar (lokal; torch yok)
uv tool install --editable . # `trp` komutunu PATH'e kurar

# sesli giriş için (faster-whisper; torch yine yok)
uv tool install --force --editable '.[voice]'

# repo içinde geliştiriyorsan
uv sync --extra voice
```

İlk çeviri, Argos'un tr→en model paketini (~110 MB) indirip önbelleğe kurar
(`~/.local/share/argos-translate`); sonraki tüm çeviriler tamamen offline'dır.

Model paketini manuel indirmek istersen:

```bash
uv run python -c "
from argostranslate import package
package.update_package_index()
pkg = next(p for p in package.get_available_packages() if p.from_code=='tr' and p.to_code=='en')
package.install_from_path(pkg.download())
"
```

## Kullanım

```bash
# çevir ve yazdır (çeviri stdout'a, uyarılar stderr'a)
trp "şu bugı düzelt, testleri koştur"

# stdin üzerinden (çok satırlı prompt'lar için)
echo "auth.ts içindeki token hatasını incele" | trp --stdin
trp -   # stdin oku

# çevir ve doğrudan opencode'a gönder
trp --run "auth.ts dosyasındaki token yenileme hatasını incele ve düzelt"

# backend seç / hedef dil seç
trp --backend ollama --lang en "prompt..."

# korumasız ham çeviri (kalite karşılaştırması için)
trp --raw "..."
```

Çeviriden korunan segmentler:

- fenced kod blokları (` ``` `) ve inline kod (`` ` ``)
- dosya yolları (`src/trp/cli.py`, `~/dev/proj`, `./test.py`)
- bilinen uzantılı dosya adları (`config.toml`, `README.md`)
- URL'ler, e-postalar, markdown linkleri
- CLI bayrakları (`--verbose`, `--model=qwen3:4b`)
- identifier'lar: `snake_case`, `UNI_SNAKE`, `camelCase`, `x86`, `v2`, `TRP`
- sürüm numaraları (`3.12`), en az bir rakam içeren hex commit hash'leri (`a3f8bc1`)
- prompt içinde yazdığın kendi `[[n]]` literalin bile dokunulmadan korunur

Çeviride bir `[[n]]` placeholder'ı kaybolursa sessizce atılmaz — çıktının
sonunda `[untranslated segments: ...]` bloğuna eklenir ve stderr'a uyarı basılır.

## Sesli giriş (lokal Whisper)

Türkçe konuşup doğrudan İngilizce prompt üretebilirsin. Kayıt `parecord`
(PulseAudio/PipeWire) ile yapılır; yazıya çevirme tamamen lokaldir
(`faster-whisper`, CPU, int8). Ses hiçbir bulut servisine gönderilmez.

```bash
trp --voice                  # konuş; bitirince Enter
trp --voice --seconds 8      # 8 saniye kaydet
trp --voice-file kayit.wav   # var olan kaydı yazıya çevir
trp --voice --run            # çeviriyi `opencode run` ile gönder
trp --voice --voice-model small   # tek seferlik hızlı model
```

Türkçe transkript stderr'a, İngilizce çeviri stdout'a yazılır:

```text
trp: kayıt hazır — konuş, bitirince Enter'a bas.
trp: yazıya çevriliyor (Whisper large-v3-turbo)...
trp: TR: şu bugı düzelt ve testleri koştur
fix this bug and run the tests
```

Varsayılan model `large-v3-turbo`; ilk sesli kullanımda ~1.6 GB model
Hugging Face önbelleğine (`~/.cache/huggingface`) indirilir. Daha hızlı ve
hafif bir seçenek için `voice_model = "small"` (~466 MB) kullanabilirsin.
Bu makinede (Ryzen 5 5600X, CPU/int8) ölçülen yaklaşık değerler:

| Model | İndirme | RAM (peak) | 17 s ses | Not |
|---|---:|---:|---:|---|
| `small` | ~466 MB | ~0.6 GB | ~2–3 s | en hızlı |
| `large-v3-turbo` | ~1.6 GB | ~1.7 GB | ~6–7 s | varsayılan, daha doğru |

`parecord` yoksa PulseAudio/PipeWire araçlarını kur (`pulseaudio-utils`).
Mikrofon kaynağını değiştirmek için `pactl list short sources` çıktısındaki
adı `voice_mic` ayarına yaz.

Sesli girişle ilgili notlar:

- Whisper, konuşulan identifier'ları yanlış yazabilir (`session_move` →
  “session move”). Transkript stderr'da görünür; göndermeden önce kontrol et.
- Whisper ve Ollama aynı RAM'i paylaşır. Bellek darsa `voice_model = "small"`
  veya `--backend argos` kullan.
- Konuşmaya “kayıt hazır” mesajından sonra başla; uzun sessizliklerde Whisper
  halüsinasyon üretebilir.
- TUI dışında kullanmak için `--voice --run` çeviriyi ayrı bir `opencode run`
  oturumuna gönderir.

### OpenCode TUI'de mikrofon

`plugin/` içindeki TUI eklentisi prompt alanının alt satırına, sağ uca bir
`mic` düğmesi ekler. Düğmeye tıkla veya `<leader>v` (`ctrl+x v`) ile kaydı
başlat; tekrar tıkla / aynı tuşa bas ile durdur ve çevir. Kayıt sırasında
`Escape` iptal eder. İngilizce çeviri, prompt imlecinin olduğu yere eklenir;
mevcut metin korunur. Göndermek için normal şekilde `Enter`'a bas.

Kayıt ve yazıya çevirme `trp --voice` içinde kalır; TUI yalnızca süreci
başlatıp durdurur. Ses buluta gönderilmez. `trp` ve ses bağımlılıkları
kurulu olmalı (`uv tool install --force --editable '.[voice]'` ve
`parecord`). Durdurduktan sonra `… en` görünürken Whisper çalışıyordur;
ilk kayıt model indirmesi yüzünden uzun sürebilir.

TUI seçenekleri `~/.config/opencode/cli.json` dosyasından verilir;
`opencode.json` seçenekleri sunucu tarafına gider ve otomatik yüklenen TUI
eklentisine aktarılmaz:

```json
{
  "plugins": [
    {
      "package": "/path/to/TRanslator/plugin",
      "options": {
        "trpPath": "/home/you/.local/bin/trp",
        "voiceKeybind": "<leader>v"
      }
    }
  ]
}
```

`trp` PATH'teyse ve varsayılan tuş uygunsa `cli.json` gerekmez. `TRP_PATH`
ortam değişkeni de `trpPath` yokken kullanılır. Sunucu tarafındaki
`opencode.json` kaydı (otomatik çeviri, `/tr`) olduğu gibi kalır. Eklenen
metin zaten İngilizce olduğu için sunucu tarafındaki otomatik çeviri ona
dokunmaz.

## OpenCode plugin'i

Repo içindeki `plugin/` dizini, OpenCode V2 için bir plugin içerir: Türkçe
prompt'lar modele ulaşmadan **önce** İngilizce'ye çevrilir. Plugin, çeviriyi
`trp --stdin` üzerinden yapar; böylece koruma katmanı, backend seçimi,
fallback ve config tek bir yerde (Python CLI'da) kalır.

- **Otomatik mod:** Türkçe görünen her prompt admission sırasında çevrilir.
- **`/tr <metin>`:** Tek seferlik zorla çeviri.
- **`/tr-off` / `/tr-on`:** Bu location için otomatik modu kapat/aç.
- **`\` ile başlayan prompt:** Aynen gönderilir (baştaki `\` silinir).

Kurulum için plugin dizinini global `~/.config/opencode/opencode.json`
dosyasına ekle:

```json
{
  "plugins": [
    {
      "package": "/path/to/TRanslator/plugin",
      "options": {
        "auto": true,
        "target": "en",
        "trpPath": "trp",
        "timeoutMs": 60000
      }
    }
  ]
}
```

Plugin `trp` çalışamazsa prompt'u çevirmeden gönderir (fail-open). Ayrıntılar
ve tüm seçenekler: [`plugin/README.md`](plugin/README.md).

## Backend'ler

| Backend | Gereklilik | Yol |
|---|---|---|
| `argos` | tr→en Argos model paketi (~110 MB, tek sefer) | offline; placeholder'lı koruma pipeline'ı |
| `ollama` (önerilen) | Ollama + çeviri modeli: **`translategemma:4b`** (`ollama pull translategemma:4b`) | lokal HTTP; model adı `translategemma` içeriyorsa resmi TranslateGemma template'i otomatik kullanılır |

TranslateGemma çeviriye özel eğitilmiş bir modeldir; genel amaçlı modellere
(qwen vb.) göre belirgin şekilde daha doğal ve sadıktır, üstelik konuşma
dilini de bozmaz. `trp`, modeli `translategemma` adıyla görünce resmi
prompt template'ini (`Turkish (tr) → English (en)` başlıklı) kendisi kurar;
`ollama_prompt = "generic"` ile genel template'e dönebilirsin. Önerilen config:

```toml
backend      = "ollama"
fallback     = "argos"
ollama_model = "translategemma:4b"
```

## Config

`${XDG_CONFIG_HOME:-~/.config}/trp/config.toml` (yoksa tümü varsayılan):

```toml
backend   = "argos"        # "argos" | "ollama"
fallback  = "ollama"       # backend başarısızsa ikinci denemede kullanılır ('' = kapalı)
source    = "tr"
target    = "en"
ollama_url     = "http://localhost:11434"
ollama_model   = "qwen3:4b"
ollama_timeout = 180.0
voice_model        = "large-v3-turbo"  # tiny/base/small/medium/large-v3-turbo veya lokal dizin
voice_language     = "tr"             # "" = otomatik algıla
voice_device       = "cpu"            # "cuda" varsa GPU
voice_compute_type = "int8"           # CPU için int8; GPU için float16
voice_prompt       = "OpenCode, trp, session_move, TypeScript, Python, CLI, plugin."
voice_mic          = ""               # PulseAudio source adı; "" = varsayılan mikrofon
```

`TRP_CONFIG=/yol/config.toml` ile alternatif konum verilir.

## Lean kurulum notu (neden torch yok)

`argostranslate` metadata'da `stanza==1.10.1` (→ torch, birkaç GB) ve `spacy`
ister; **ikisi de çalışma zamanında kullanılmaz**:

- stanza, çeviri paketinin *içinde* stanza SBD modeli varsa devreye girer;
  Argos tr→en paketinde yok, `trp` her zaman `ARGOS_CHUNK_TYPE=MINISBD` ile
  MiniSBD kullanır.
- spacy try/except ile opsiyoneldir ve yalnızca `ARGOS_CHUNK_TYPE=SPACY` modunda
  kullanılır.

Bu yüzden `vendor/stanza` ve `vendor/spacy` altında küçük stub'lar sağlıyoruz:
`uv` bu isimleri workspace kaynaklarından çözümler, torch yüklenmez ve her
`trp` çağrısı ~0.2 s'de başlar. Stub'lar normal akışta hiç çağrılmaz; bir gün
çağrılırlarsa anlamlı bir hata fırlatır (sessiz bozukluk yok).

`voice` extra'sı da torch getirmez: `faster-whisper` CTranslate2 + PyAV
kullanır ve yalnızca `'.[voice]'` ile kurulur. `av<19` sabitlendi; çünkü
`faster-whisper` 1.2.1, PyAV 19'da kaldırılan `metadata_errors` parametresini
kullanıyor.

## Limitasyonlar

- Türkçe ek korunan token'la bitişikse (`config.toml'u`) ek bölgesi çeviride
  bozuk kalabilir; identifier'ı backtick veya boşlukla ayırırsan daha temiz olur.
- Büyük harfle yazılmış düz Türkçe vurgular (`SADECE`) çevrilir; yalnızca
  bilinen teknik kısaltmalar (HTTP, API, JSON, ...) korunur. Kendi büyük harfli
  özel adını korumak istersen identifier kurallarına sok (`MyAddon`) veya
  backtick'le sar.
- Argos tr→en kalitesi küçük modeldir: kısa, net emirlerde iyi; uzun/karmaşık,
  konuşma dili girişte zayıf — bu durum için `fallback = "ollama"` kullan.
- Argos indeksinde tr→zh paketinin varlığı garanti değil; kalıcı hedef dil için
  `--backend ollama` önerilir.
- `--run` çeviri metnini stderr'da gösterir; opencode stdout'u sana kalır.

## Lisans

Copyright (C) 2026 Sivas.

Bu proje **GNU General Public License, sürüm 3 veya sonrası**
(`GPL-3.0-or-later`) altında lisanslanmıştır. Lisansın tam metni
[`COPYING`](COPYING) dosyasındadır.

Bu program özgür yazılımdır: değiştirebilir ve dağıtabilirsiniz; ancak
dağıttığınız değiştirilmiş sürümler de aynı lisans altında olmalıdır.
Program, yürürlükteki yasaların izin verdiği ölçüde **hiçbir garanti
verilmeksizin** sunulur.

## Geliştirme

```bash
uv run pytest                 # segmentasyon ve ses birim testleri (argostranslate gerekmez)
node --test plugin/*.test.js  # sunucu plugin'i ve TUI ses denetleyicisi
uv run trp "deneme"           # venv içinden çalıştır
```
