"""Yerelde çalışan açık kaynaklı dil modeliyle URL tespiti: gömme çıkarımı ve istemle sınıflandırma.

Model bu makinede çalışır; URL'ler hiçbir üçüncü taraf LLM hizmetine gönderilmez.
"""
from __future__ import annotations

import hashlib
from pathlib import Path

import numpy as np

from .config import LLM_MODEL, MODELS

SYSTEM = ("You are a security analyst. Decide whether the given URL is a phishing URL or a legitimate URL. "
          "Answer with exactly one word: phishing or legitimate.")
MAX_TOKENS = 96


class LocalLLM:
    def __init__(self, model_name: str = LLM_MODEL, device: str | None = None):
        import torch
        from transformers import AutoModelForCausalLM, AutoTokenizer

        self.torch = torch
        import os
        self.device = device or os.environ.get("PHISHDET_DEVICE") or ("cuda" if torch.cuda.is_available() else "cpu")
        self.name = model_name
        self.tok = AutoTokenizer.from_pretrained(model_name)
        self.tok.padding_side = "left"
        if self.tok.pad_token_id is None:
            self.tok.pad_token = self.tok.eos_token
        dtype = torch.float16 if self.device == "cuda" else torch.float32
        self.model = AutoModelForCausalLM.from_pretrained(model_name, dtype=dtype).to(self.device).eval()
        self._ids = (self.tok.encode("phishing", add_special_tokens=False)[0],
                     self.tok.encode("legitimate", add_special_tokens=False)[0])

    def embed(self, urls, batch_size: int = 128) -> np.ndarray:
        """Son katman gizli durumlarının dikkat maskesiyle ağırlıklı ortalaması."""
        torch = self.torch
        out = []
        order = np.argsort([len(u) for u in urls])  # benzer uzunlukları aynı yığına koy
        for i in range(0, len(urls), batch_size):
            idx = order[i:i + batch_size]
            enc = self.tok([urls[j] for j in idx], return_tensors="pt", padding=True, truncation=True,
                           max_length=MAX_TOKENS).to(self.device)
            with torch.inference_mode():
                h = self.model(**enc, output_hidden_states=True).hidden_states[-1].float()
            m = enc["attention_mask"].unsqueeze(-1).float()
            out.append(((h * m).sum(1) / m.sum(1).clamp(min=1)).cpu().numpy())
        emb = np.concatenate(out) if out else np.zeros((0, self.model.config.hidden_size), np.float32)
        res = np.empty_like(emb)
        res[order] = emb
        return res

    def embed_cached(self, urls, tag: str, cache_dir: Path | None = None) -> np.ndarray:
        cache_dir = cache_dir or (MODELS / "_embed_cache")
        cache_dir.mkdir(parents=True, exist_ok=True)
        h = hashlib.sha256(("\n".join(urls) + self.name).encode("utf-8", "surrogatepass")).hexdigest()[:16]
        f = cache_dir / f"{tag}_{h}.npy"
        if f.exists():
            return np.load(f)
        e = self.embed(list(urls))
        np.save(f, e)
        return e

    def _prompt(self, url: str, shots) -> str:
        msgs = [{"role": "system", "content": SYSTEM}]
        for u, y in shots:
            msgs.append({"role": "user", "content": f"URL: {u}"})
            msgs.append({"role": "assistant", "content": "phishing" if y == 1 else "legitimate"})
        msgs.append({"role": "user", "content": f"URL: {url[:400]}"})
        return self.tok.apply_chat_template(msgs, tokenize=False, add_generation_prompt=True)

    def prompt_scores(self, urls, shots=(), batch_size: int | None = None) -> np.ndarray:
        """İstemle sınıflandırma: 'phishing' ve 'legitimate' ilk belirteçlerinin olasılık oranı.

        PHISHDET_LLM_BATCH (yığın boyutu) ve PHISHDET_LLM_SLEEP (yığınlar arası bekleme, sn) ortam
        değişkenleriyle GPU yükü kısılabilir; sonuçlar değişmez, yalnızca süre uzar.
        """
        import os
        import time
        torch = self.torch
        batch_size = batch_size or int(os.environ.get("PHISHDET_LLM_BATCH", "32"))
        pause = float(os.environ.get("PHISHDET_LLM_SLEEP", "0"))
        scores = np.zeros(len(urls), dtype=np.float32)
        order = np.argsort([len(u) for u in urls])
        for i in range(0, len(urls), batch_size):
            if pause and i:
                time.sleep(pause)
            idx = order[i:i + batch_size]
            enc = self.tok([self._prompt(urls[j], shots) for j in idx], return_tensors="pt", padding=True,
                           add_special_tokens=False).to(self.device)
            with torch.inference_mode():
                # Çıkış katmanı yalnızca son konuma uygulanır: tüm konumlar için sözlük boyutunda
                # logit üretmek (yığın x uzunluk x ~152 bin) GPU belleğini gereksiz yere doldurur.
                last = self.model.model(**enc).last_hidden_state[:, -1, :]
                logits = self.model.lm_head(last).float()
            two = logits[:, list(self._ids)]
            scores[idx] = torch.softmax(two, dim=-1)[:, 0].cpu().numpy()
        return scores
