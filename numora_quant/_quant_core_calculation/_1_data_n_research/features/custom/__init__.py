"""
features/custom/ — DROP-IN feature plugins.

Letakkan file Python apa pun di folder ini, definisikan fungsi dengan decorator
`@register_feature(...)`, dan langsung tersedia via `load_features(features=[...])`.

Contoh struktur:
    features/custom/
    ├── __init__.py          (file ini, jangan diedit)
    ├── my_rsi.py            ← drop file kamu di sini
    ├── my_strategy_signal.py
    └── ...

File-file di folder ini di-import otomatis saat Pilar 1 di-load (lihat
`features/registry.py::load_plugin_features`).

Tidak ada side-effect berbahaya: kalau file kamu raise error saat import,
loader akan log warning dan lanjut — tidak crash app.
"""
