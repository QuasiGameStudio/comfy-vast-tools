# comfy-vast-tools

Wallpaper generator di atas image Vast.ai `vastai/comfy`. ComfyUI + Qwen Image 2.1 tetap dari template Vast. App FastAPI di repo ini membaca prompt dari CSV/Excel, memanggil ComfyUI, lalu menampilkan hasilnya.

## Template Vast.ai

Pakai image:

```text
vastai/comfy:v0.37.0-cuda-12.9-py312
```

Launch mode: **Jupyter + SSH**

Disk: **50 GB**

### Ports

Tambahkan port app:

```text
7888
```

Port lain tetap seperti template ComfyUI:

```text
1111
8080
8188
8288
8384
72299
```

### Environment

`PORTAL_CONFIG`:

```text
localhost:1111:11111:/:Instance Portal|localhost:8188:18188:/:ComfyUI|localhost:8288:18288:/docs:API Wrapper|localhost:8188:18188:/:ComfyUI|localhost:8080:18080:/:Jupyter|localhost:8080:8080:/terminals/1:Jupyter Terminal|localhost:8384:18384:/:Syncthing|localhost:7888:17888:/:Wallpaper App
```

Env lain yang sudah dipakai template lama tetap boleh. App listen di **17888**, bukan 8080, karena 8080 dipakai Jupyter.

### On-start script

Ganti seluruh On-Start Script dengan isi [`tools/onstart.sh`](tools/onstart.sh).

Atau, setelah perubahan ini ada di GitHub `main`:

```bash
curl -fsSL https://raw.githubusercontent.com/QuasiGameStudio/comfy-vast-tools/main/tools/onstart.sh | bash
```

Jangan pakai on-start lama yang memanggil `/workspace/entrypoint.sh` dan start app di port 8080.

## Yang diperbaiki

- Entrypoint Vast yang benar: `/opt/instance-tools/bin/entrypoint.sh`
- Provisioning workflow/model Qwen Image 2.1 tetap dijalankan
- Tunggu ComfyUI sampai siap, termasuk saat download model
- App tidak bentrok dengan Jupyter
- Prompt dibaca dari file CSV/Excel, tidak di-generate LLM di app
- Workflow Qwen dikirim ke ComfyUI dalam format API
- Disk dicek saat boot; template harus 50 GB

## Format file prompt

Kolom wajib: `prompt`

Kolom opsional: `negative_prompt`, `width`, `height`, `steps`, `cfg`, `sampler`, `scheduler`, `seed`

Contoh: [`tools/app/sample_prompts.csv`](tools/app/sample_prompts.csv)

Upload file itu di UI app, lalu klik Generate.

Saat generate berjalan, tombol **Stop** menghentikan job yang sedang jalan dan mengosongkan queue ComfyUI. Gambar yang sudah selesai tetap tampil.

Klik foto di gallery untuk preview penuh. **Download All** mengunduh semua hasil generate sebagai file ZIP.

## Log

Kalau boot gagal, cek:

```bash
cat /workspace/onstart-apps.log
```
