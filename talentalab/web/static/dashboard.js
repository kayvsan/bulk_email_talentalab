// Dashboard TalentaLab: Sidebar (collapse / mobile), tema, dan navigasi halaman terpisah.

const sidebar = document.getElementById('sidebar');
const backdrop = document.getElementById('sidebarBackdrop');
const iconMenu = document.getElementById('toggleIconMenu');
const iconClose = document.getElementById('toggleIconClose');

// ================= THEME MANAGEMENT =================
function toggleTheme() {
  const current = document.documentElement.dataset.theme;
  const next = current === 'light' ? 'dark' : 'light';
  document.documentElement.dataset.theme = next;
  localStorage.setItem('tl-theme', next);
  updateThemeButtonAria();
}

function updateThemeButtonAria() {
  const btn = document.getElementById('themeToggle');
  if (!btn) return;
  const isLight = document.documentElement.dataset.theme === 'light';
  btn.setAttribute('title', isLight ? 'Beralih ke mode gelap' : 'Beralih ke mode terang');
  btn.setAttribute('aria-label', isLight ? 'Beralih ke mode gelap' : 'Beralih ke mode terang');
}

if (window.matchMedia) {
  window.matchMedia('(prefers-color-scheme: light)').addEventListener('change', e => {
    if (!localStorage.getItem('tl-theme')) {
      document.documentElement.dataset.theme = e.matches ? 'light' : 'dark';
      updateThemeButtonAria();
    }
  });
}

// ================= SIDEBAR (COLLAPSE & MOBILE) =================
function updateToggleIcon() {
  const isMobile = window.innerWidth <= 900;
  const showClose = isMobile && sidebar.classList.contains('open');
  if (!showClose) {
    iconMenu.style.display = 'block';
    iconClose.style.display = 'none';
  } else {
    iconMenu.style.display = 'none';
    iconClose.style.display = 'block';
  }
}

function toggleSidebarCollapse() {
  if (window.innerWidth <= 900) {
    const isOpen = sidebar.classList.toggle('open');
    backdrop.classList.toggle('open', isOpen);
  } else {
    sidebar.classList.toggle('collapsed');
  }
  updateToggleIcon();
}

function toggleSidebar(open) {
  if (open) {
    sidebar.classList.add('open');
    backdrop.classList.add('open');
  } else {
    sidebar.classList.remove('open');
    backdrop.classList.remove('open');
  }
  updateToggleIcon();
}

// ================= SYNC NAVIGATION & TOPBAR =================
function syncNav() {
  const content = document.querySelector('.content');
  if (!content) return;

  const activePage = content.dataset.active;
  const pageTitle = content.dataset.title;

  if (activePage) {
    document.querySelectorAll('.nav-item[data-page]').forEach(item => {
      if (item.dataset.page === activePage) {
        item.classList.add('active');
      } else {
        item.classList.remove('active');
      }
    });
  }

  if (pageTitle) {
    const topbarTitle = document.querySelector('.topbar-title');
    if (topbarTitle) {
      topbarTitle.textContent = pageTitle.trim();
    }
    document.title = pageTitle.trim() + ' · TalentaLab Bulk Email';
  }
}

// Immediate active visual feedback on sidebar click
document.addEventListener('click', (e) => {
  const link = e.target.closest('.nav-link');
  if (!link) return;
  const item = link.closest('.nav-item');
  if (!item || item.dataset.ext) return;
  document.querySelectorAll('.nav-item').forEach(el => el.classList.remove('active'));
  item.classList.add('active');
  if (window.innerWidth <= 900) {
    toggleSidebar(false);
  }
});

// Hook into HTMX after content is settled (hx-boost page transitions)
document.addEventListener('htmx:afterSettle', (evt) => {
  syncNav();
  initCustomSelects();
  syncEditorBagian();
  // Hanya saat pindah halaman; polling partial tidak boleh menggeser scroll.
  if (evt.detail.boosted) window.scrollTo({ top: 0, behavior: 'instant' });
});

// ================= LOG: pertahankan posisi scroll saat polling =================
// Kalau sedang di paling bawah (atau baru dimuat), ikuti baris terbaru.
let _logScroll = null;
document.addEventListener('htmx:beforeSwap', (evt) => {
  if (!evt.detail.target || evt.detail.target.id !== 'log') return;
  const el = evt.detail.target.querySelector('pre.log');
  _logScroll = el && el.scrollHeight - el.scrollTop - el.clientHeight > 8 ? el.scrollTop : null;
});
document.addEventListener('htmx:afterSwap', (evt) => {
  if (!evt.detail.target || evt.detail.target.id !== 'log') return;
  const el = evt.detail.target.querySelector('pre.log');
  if (el) el.scrollTop = _logScroll === null ? el.scrollHeight : _logScroll;
});

// ================= TRIAL: jangan ganti tabel saat dropdown status terbuka =================
// Tanpa ini, polling tabel menutup dropdown yang sedang dipakai; putaran berikutnya memuat ulang.
document.addEventListener('htmx:beforeSwap', (evt) => {
  const t = evt.detail.target;
  if (t && t.id === 'tabel-trial' && t.querySelector('.cselect.open')) evt.detail.shouldSwap = false;
});

// Handle browser back / forward navigation
window.addEventListener('popstate', () => {
  setTimeout(syncNav, 50);
});
document.addEventListener('htmx:historyRestore', () => {
  syncNav();
});

// Close mobile sidebar immediately when a navigation link is clicked
document.addEventListener('htmx:beforeRequest', (evt) => {
  const trigger = evt.detail.elt;
  if (trigger && (trigger.closest('.nav-link') || trigger.closest('.sidebar'))) {
    if (window.innerWidth <= 900) {
      toggleSidebar(false);
    }
  }
});

// ================= MODAL EDIT EMAIL =================
function bukaModalEditEmail(btn) {
  const modal = document.getElementById('modal-edit-email');
  const form = document.getElementById('form-edit-email');
  const input = document.getElementById('edit-email-input');
  const label = document.getElementById('edit-email-ssb');
  if (!modal || !form || !input) return;
  form.dataset.id = btn.dataset.id || '';
  input.value = btn.dataset.email || '';
  if (label) label.textContent = btn.dataset.name || '';
  modal.showModal();
  input.focus();
  input.select();
}

function simpanModalEditEmail(evt, form) {
  evt.preventDefault();
  const id = form.dataset.id;
  const input = document.getElementById('edit-email-input');
  const email = (input ? input.value : '').trim();
  if (!id || !email) return false;
  htmx.ajax('POST', '/api/ssb/' + encodeURIComponent(id) + '/email', {
    target: '#pesan',
    values: { email }
  });
  const modal = document.getElementById('modal-edit-email');
  if (modal) modal.close();
  return false;
}

// ================= MODAL KONFIRMASI (HTMX hx-confirm) =================
let _pendingConfirm = null;
document.addEventListener('htmx:confirm', (evt) => {
  if (!evt.detail.question) return;
  const modal = document.getElementById('modal-konfirmasi');
  const msgEl = document.getElementById('confirm-message');
  const okBtn = document.getElementById('confirm-ok');
  if (!modal || !msgEl || !okBtn) return;

  evt.preventDefault();
  msgEl.textContent = evt.detail.question;
  _pendingConfirm = () => evt.detail.issueRequest(true);
  modal.showModal();
  okBtn.focus();
});

document.addEventListener('click', (evt) => {
  if (evt.target && evt.target.id === 'confirm-ok') {
    const modal = document.getElementById('modal-konfirmasi');
    const fn = _pendingConfirm;
    _pendingConfirm = null;
    if (modal) modal.close();
    if (fn) fn();
  }
});

// ================= TOAST AUTO-DISMISS =================
let _toastTimer = null;
document.addEventListener('htmx:afterSwap', (evt) => {
  if (!evt.detail.target || evt.detail.target.id !== 'pesan') return;
  const toast = evt.detail.target.querySelector('.toast');
  if (!toast) return;
  if (_toastTimer) clearTimeout(_toastTimer);
  _toastTimer = setTimeout(() => {
    toast.classList.add('toast-hide');
    setTimeout(() => toast.remove(), 260);
  }, 4000);
});

// Listener untuk refresh preview iframe saat konten diupdate
document.addEventListener('kontenUpdated', () => {
  tandaiKotor(false);
  const iframe = document.getElementById('email-preview-iframe');
  if (iframe && iframe.contentWindow) {
    iframe.contentWindow.location.reload();
  }
});

// ================= EDITOR BAGIAN EMAIL (EVENT DELEGATION) =================
let _bagianUid = 1;
function _nextUid() {
  return 'u' + (++_bagianUid) + '_' + Date.now();
}

function tandaiKotor(kotor) {
  const badge = document.getElementById('konten-dirty');
  if (badge) badge.hidden = !kotor;
}

function syncEditorBagian() {
  const list = document.getElementById('daftar-bagian');
  if (!list) return;
  const cards = Array.from(list.querySelectorAll(':scope > .bagian-card'));
  cards.forEach((card, idx) => {
    const up = card.querySelector('[data-aksi="naik"]');
    const down = card.querySelector('[data-aksi="turun"]');
    if (up) up.disabled = idx === 0;
    if (down) down.disabled = idx === cards.length - 1;

    card.querySelectorAll('.bagian-items').forEach((wrap) => {
      const jenis = wrap.dataset.itemJenis;
      const min = parseInt(wrap.dataset.min || '1', 10);
      const max = parseInt(wrap.dataset.max || '8', 10);
      const items = Array.from(wrap.querySelectorAll(':scope > [data-item]'));
      const prefix = jenis === 'tombol' ? 'Tombol' : 'Kartu';
      items.forEach((it, i) => {
        const num = it.querySelector('.bagian-item-num');
        if (num) num.textContent = `${prefix} #${i + 1}`;
        const del = it.querySelector('[data-aksi="hapus-item"]');
        if (del) del.disabled = items.length <= min;
      });
      const addBtn = card.querySelector(`[data-aksi="tambah-item"][data-item-jenis="${jenis}"]`);
      if (addBtn) addBtn.disabled = items.length >= max;
    });
  });

  const maks = parseInt(list.dataset.maks || '30', 10);
  document.querySelectorAll('[data-aksi="tambah-bagian"]').forEach((btn) => {
    btn.disabled = cards.length >= maks;
  });
}

function _cloneTemplateWithUid(tpl) {
  const htmlStr = tpl.innerHTML.replace(/__UID__/g, _nextUid());
  const tmp = document.createElement('div');
  tmp.innerHTML = htmlStr.trim();
  return tmp.firstElementChild;
}

document.addEventListener('click', (evt) => {
  const btn = evt.target.closest('[data-aksi]');
  if (!btn) return;
  const aksi = btn.dataset.aksi;

  if (aksi === 'naik' || aksi === 'turun' || aksi === 'hapus') {
    const card = btn.closest('.bagian-card');
    if (!card || !card.parentElement) return;
    if (aksi === 'naik' && card.previousElementSibling) {
      card.parentElement.insertBefore(card, card.previousElementSibling);
    } else if (aksi === 'turun' && card.nextElementSibling) {
      card.parentElement.insertBefore(card.nextElementSibling, card);
    } else if (aksi === 'hapus') {
      card.remove();
    }
    syncEditorBagian();
    tandaiKotor(true);
    return;
  }

  if (aksi === 'tambah-bagian') {
    const jenis = btn.dataset.jenis;
    const list = document.getElementById('daftar-bagian');
    const tpl = document.getElementById('tpl-bagian-' + jenis);
    if (!list || !tpl) return;
    const maks = parseInt(list.dataset.maks || '30', 10);
    if (list.querySelectorAll(':scope > .bagian-card').length >= maks) return;
    const node = _cloneTemplateWithUid(tpl);
    if (node) {
      list.appendChild(node);
      syncEditorBagian();
      tandaiKotor(true);
      node.scrollIntoView({ behavior: 'smooth', block: 'nearest' });
    }
    return;
  }

  if (aksi === 'tambah-item') {
    const jenis = btn.dataset.itemJenis;
    const card = btn.closest('.bagian-card');
    const wrap = card ? card.querySelector(`.bagian-items[data-item-jenis="${jenis}"]`) : null;
    const tpl = document.getElementById('tpl-item-' + jenis);
    if (!wrap || !tpl) return;
    const max = parseInt(wrap.dataset.max || '8', 10);
    if (wrap.querySelectorAll(':scope > [data-item]').length >= max) return;
    const node = _cloneTemplateWithUid(tpl);
    if (node) {
      wrap.appendChild(node);
      syncEditorBagian();
      tandaiKotor(true);
    }
    return;
  }

  if (aksi === 'hapus-item') {
    const item = btn.closest('[data-item]');
    const wrap = item ? item.parentElement : null;
    if (!item || !wrap) return;
    const min = parseInt(wrap.dataset.min || '1', 10);
    if (wrap.querySelectorAll(':scope > [data-item]').length <= min) return;
    item.remove();
    syncEditorBagian();
    tandaiKotor(true);
  }
});

document.addEventListener('input', (evt) => {
  if (evt.target && evt.target.closest && evt.target.closest('#form-konten')) {
    tandaiKotor(true);
  }
});
document.addEventListener('change', (evt) => {
  if (evt.target && evt.target.closest && evt.target.closest('#form-konten')) {
    tandaiKotor(true);
  }
});

// Ganti template yang diedit (konfirmasi kalau ada perubahan belum disimpan)
document.addEventListener('change', (evt) => {
  const sel = evt.target;
  if (!sel || sel.id !== 'pilih-template-edit') return;
  const badge = document.getElementById('konten-dirty');
  if (badge && !badge.hidden && !confirm('Perubahan belum disimpan akan hilang. Pindah template?')) {
    sel.value = sel.dataset.aktif;
    sel._sinkron?.();
    return;
  }
  location.href = sel.value ? '/konten?template=' + encodeURIComponent(sel.value) : '/konten';
});

// Preview warna langsung berganti tanpa menyimpan
function ambilWarnaCustom(form) {
  const warna = {};
  form.querySelectorAll('[data-warna]').forEach((el) => { warna[el.dataset.warna] = el.value; });
  return warna;
}

function rasioKontras(a, b) {
  const terang = (hex) => {
    const [r, g, bl] = [1, 3, 5].map((i) => {
      const c = parseInt(hex.slice(i, i + 2), 16) / 255;
      return c <= 0.04045 ? c / 12.92 : ((c + 0.055) / 1.055) ** 2.4;
    });
    return 0.2126 * r + 0.7152 * g + 0.0722 * bl;
  };
  const [tinggi, rendah] = [terang(a), terang(b)].sort((x, y) => y - x);
  return (tinggi + 0.05) / (rendah + 0.05);
}

document.addEventListener('change', (evt) => {
  if (!evt.target.matches || !evt.target.matches('#konten-tema input, #warna-custom input')) return;
  const form = evt.target.closest('#form-konten');
  const iframe = document.getElementById('email-preview-iframe');
  if (!form || !iframe) return;
  const tema = form.querySelector('input[name="tema"]:checked')?.value || 'dark';
  const warna = ambilWarnaCustom(form);

  const peringatan = document.getElementById('warna-peringatan');
  if (peringatan) peringatan.hidden = rasioKontras(warna.teks, warna.latar) >= 3;
  const contoh = form.querySelector('input[value="custom"] ~ .tema-contoh');
  if (contoh) {
    contoh.style.background = warna.latar;
    contoh.querySelectorAll('i').forEach((titik, i) => {
      titik.style.background = [warna.teks, warna.aksen, warna.kartu][i];
    });
  }

  const url = new URL(iframe.src, location.href);
  url.searchParams.set('tema', tema);
  Object.entries(warna).forEach(([kunci, nilai]) => url.searchParams.set(kunci, nilai));
  iframe.src = url.href;
});

function kumpulkanDataKonten(form) {
  const subjectEl = form.querySelector('#konten-subject');
  const footerEl = form.querySelector('#konten-footer');
  const cards = form.querySelectorAll('#daftar-bagian > .bagian-card');
  const bagian = [];

  cards.forEach((card) => {
    const jenis = card.dataset.jenis;
    if (jenis === 'badge') {
      bagian.push({
        jenis: 'badge',
        tag: (card.querySelector('[data-field="tag"]')?.value || '').trim(),
        teks: (card.querySelector('[data-field="teks"]')?.value || '').trim(),
      });
    } else if (jenis === 'judul') {
      bagian.push({
        jenis: 'judul',
        baris: card.querySelector('[data-field="baris"]')?.value || '',
      });
    } else if (jenis === 'teks') {
      const checkedUkuran = card.querySelector('[data-radio-group="ukuran"] input[type="radio"]:checked');
      bagian.push({
        jenis: 'teks',
        isi: card.querySelector('[data-field="isi"]')?.value || '',
        sapaan: Boolean(card.querySelector('[data-field="sapaan"]')?.checked),
        ukuran: checkedUkuran ? checkedUkuran.value : 'normal',
      });
    } else if (jenis === 'kartu') {
      const items = [];
      card.querySelectorAll('.bagian-items > [data-item]').forEach((it) => {
        items.push({
          label: (it.querySelector('[data-field="label"]')?.value || '').trim(),
          judul: (it.querySelector('[data-field="judul"]')?.value || '').trim(),
          isi: it.querySelector('[data-field="isi"]')?.value || '',
          sorot: Boolean(it.querySelector('[data-field="sorot"]')?.checked),
        });
      });
      bagian.push({ jenis: 'kartu', items });
    } else if (jenis === 'tombol') {
      const items = [];
      card.querySelectorAll('.bagian-items > [data-item]').forEach((it) => {
        const checkedGaya = it.querySelector('[data-radio-group="gaya"] input[type="radio"]:checked');
        items.push({
          label: (it.querySelector('[data-field="label"]')?.value || '').trim(),
          link: (it.querySelector('[data-field="link"]')?.value || '').trim(),
          gaya: checkedGaya ? checkedGaya.value : 'utama',
        });
      });
      bagian.push({ jenis: 'tombol', items });
    } else if (jenis === 'poin') {
      bagian.push({
        jenis: 'poin',
        isi: card.querySelector('[data-field="isi"]')?.value || '',
      });
    } else if (jenis === 'garis') {
      bagian.push({ jenis: 'garis' });
    }
  });

  return {
    tema: form.querySelector('input[name="tema"]:checked')?.value || 'dark',
    warna: ambilWarnaCustom(form),
    subject: subjectEl ? subjectEl.value : '',
    bagian,
    footer: footerEl ? footerEl.value : '',
  };
}

document.addEventListener('htmx:configRequest', (evt) => {
  if (evt.detail.elt && evt.detail.elt.id === 'form-konten') {
    const payload = kumpulkanDataKonten(evt.detail.elt);
    evt.detail.parameters = { data: JSON.stringify(payload) };
  }
  if (evt.detail.elt && evt.detail.elt.id === 'btn-template-baru') {
    const payload = kumpulkanDataKonten(document.getElementById('form-konten'));
    evt.detail.parameters = {
      nama: document.getElementById('template-nama-baru').value,
      data: JSON.stringify(payload),
    };
  }
});

// ================= CUSTOM DROPDOWN (ENHANCE <select>) =================
function closeAllCustomSelects(except) {
  document.querySelectorAll('.cselect.open').forEach(el => {
    if (el === except) return;
    el.classList.remove('open', 'drop-up');
    const trig = el.querySelector('.cselect-trigger');
    if (trig) trig.setAttribute('aria-expanded', 'false');
  });
}

function initCustomSelects(root = document) {
  root.querySelectorAll('select:not([data-custom-select])').forEach(sel => {
    sel.dataset.customSelect = '1';
    sel.classList.add('cselect-native');

    const wrap = document.createElement('div');
    wrap.className = 'cselect';
    if (sel.closest('.ops-filter-grid')) wrap.classList.add('cselect-block');

    const trigger = document.createElement('button');
    trigger.type = 'button';
    trigger.className = 'cselect-trigger';
    trigger.setAttribute('aria-haspopup', 'listbox');
    trigger.setAttribute('aria-expanded', 'false');
    if (sel.title) trigger.title = sel.title;

    const labelSpan = document.createElement('span');
    labelSpan.className = 'cselect-label';
    const chev = document.createElementNS('http://www.w3.org/2000/svg', 'svg');
    chev.setAttribute('viewBox', '0 0 24 24');
    chev.setAttribute('class', 'cselect-chevron');
    chev.innerHTML = '<polyline points="6 9 12 15 18 9"></polyline>';
    trigger.append(labelSpan, chev);

    const menu = document.createElement('div');
    menu.className = 'cselect-menu';
    menu.setAttribute('role', 'listbox');

    const sync = () => {
      const selected = sel.options[sel.selectedIndex] || sel.options[0];
      labelSpan.textContent = selected ? selected.textContent : '';
      trigger.disabled = sel.disabled;
      menu.querySelectorAll('.cselect-option').forEach(btn => {
        const isSel = btn.dataset.value === sel.value;
        btn.classList.toggle('selected', isSel);
        btn.setAttribute('aria-selected', isSel ? 'true' : 'false');
      });
    };

    // data-cari: ada kotak pencarian tetap di atas menu mengambang (overlay)
    const cari = sel.hasAttribute('data-cari') ? document.createElement('input') : null;
    const listWrap = cari ? document.createElement('div') : menu;
    let searchWrap = null;
    let emptyMsg = null;
    let saring = null;

    if (cari) {
      wrap.classList.add('cselect-block', 'cselect-searchable');
      searchWrap = document.createElement('div');
      searchWrap.className = 'cselect-search-wrap';
      listWrap.className = 'cselect-list';

      cari.type = 'search';
      cari.className = 'cselect-cari';
      cari.placeholder = 'Ketik untuk mencari…';
      cari.setAttribute('aria-label', 'Cari pilihan');
      searchWrap.appendChild(cari);

      emptyMsg = document.createElement('div');
      emptyMsg.className = 'cselect-empty';
      emptyMsg.textContent = 'Tidak ditemukan';
      emptyMsg.hidden = true;

      saring = () => {
        const q = cari.value.trim().toLowerCase();
        let ada = false;
        listWrap.querySelectorAll('.cselect-option').forEach(btn => {
          const cocok = btn.textContent.toLowerCase().includes(q);
          btn.hidden = !cocok;
          if (cocok) ada = true;
        });
        emptyMsg.hidden = ada;
      };
      cari.addEventListener('input', saring);
      cari.addEventListener('change', (e) => e.stopPropagation());
      cari.addEventListener('keydown', (e) => {
        if (e.key === 'Enter') { // jangan sampai mengirim form
          e.preventDefault();
          listWrap.querySelector('.cselect-option:not([hidden])')?.click();
        } else if (e.key === 'Escape') { // tutup menunya saja, bukan modalnya
          e.preventDefault();
          e.stopPropagation();
          closeAllCustomSelects();
          trigger.focus();
        }
      });
    }

    // Dipanggil lagi lewat sel._bangun() setelah opsi diganti skrip
    const bangun = () => {
      listWrap.textContent = '';
      if (cari) {
        cari.value = '';
        if (!searchWrap.parentNode) {
          menu.textContent = '';
          menu.append(searchWrap, listWrap);
        }
      }
      Array.from(sel.options).forEach(opt => {
        const item = document.createElement('button');
        item.type = 'button';
        item.className = 'cselect-option';
        item.setAttribute('role', 'option');
        item.dataset.value = opt.value;
        item.innerHTML =
          '<span class="cselect-opt-text"></span>' +
          '<svg class="cselect-check" viewBox="0 0 24 24"><polyline points="20 6 9 17 4 12"></polyline></svg>';
        item.querySelector('.cselect-opt-text').textContent = opt.textContent;
        item.addEventListener('click', () => {
          if (sel.value !== opt.value) {
            sel.value = opt.value;
            sync();
            sel.dispatchEvent(new Event('change', { bubbles: true }));
          }
          closeAllCustomSelects();
        });
        listWrap.appendChild(item);
      });
      if (emptyMsg) {
        emptyMsg.hidden = listWrap.children.length > 0;
        listWrap.appendChild(emptyMsg);
      }
      sync();
    };

    trigger.addEventListener('click', (e) => {
      e.stopPropagation();
      const willOpen = !wrap.classList.contains('open');
      closeAllCustomSelects(wrap);
      if (willOpen) {
        if (cari && saring) {
          cari.value = '';
          saring();
        }
        const rect = trigger.getBoundingClientRect();
        const modalCard = trigger.closest('.ssb-modal-card');
        const bottomEdge = modalCard
          ? Math.min(window.innerHeight, modalCard.getBoundingClientRect().bottom)
          : window.innerHeight;
        const topEdge = modalCard
          ? Math.max(0, modalCard.getBoundingClientRect().top)
          : 0;
        const spaceBelow = bottomEdge - rect.bottom;
        const spaceAbove = rect.top - topEdge;
        wrap.classList.toggle('drop-up', spaceBelow < 235 && spaceAbove > spaceBelow);
      } else {
        wrap.classList.remove('drop-up');
      }
      wrap.classList.toggle('open', willOpen);
      trigger.setAttribute('aria-expanded', willOpen ? 'true' : 'false');
      if (willOpen) {
        requestAnimationFrame(() => {
          listWrap.querySelector('.cselect-option.selected')?.scrollIntoView({ block: 'nearest' });
          cari?.focus({ preventScroll: true });
        });
      }
    });

    sel._sinkron = sync; // dipakai saat nilai diubah lewat skrip
    sel._bangun = bangun;
    sel.parentNode.insertBefore(wrap, sel);
    wrap.append(sel, trigger, menu);
    bangun();

    if (sel.form && !sel.form.dataset.cselectResetBound) {
      sel.form.dataset.cselectResetBound = '1';
      sel.form.addEventListener('reset', () => {
        setTimeout(() => {
          sel.form.querySelectorAll('select[data-custom-select]').forEach(x => x._sinkron?.());
        }, 0);
      });
    }
  });
}

document.addEventListener('click', (e) => {
  if (!e.target.closest('.cselect')) closeAllCustomSelects();
});
document.addEventListener('keydown', (e) => {
  if (e.key === 'Escape') closeAllCustomSelects();
});

// ================= DROPDOWN PROVINSI & KOTA =================
function isiOpsi(sel, daftar, kosong, terpilih = '') {
  sel.textContent = '';
  sel.add(new Option(kosong, ''));
  daftar.forEach((nama) => sel.add(new Option(nama, nama)));
  // Nilai lama yang tidak ada lagi tetap ditampilkan supaya tidak hilang diam-diam
  if (terpilih && !daftar.includes(terpilih)) sel.add(new Option(`${terpilih} (tidak ada di data)`, terpilih));
  sel.value = terpilih;
  sel._bangun?.();
}

function bacaJson(id) {
  const el = document.getElementById(id);
  return el ? JSON.parse(el.textContent) : null;
}

function isiKotaSsb(provinsi) {
  const sel = document.getElementById('ssb-kota');
  if (!sel) return;
  const daftar = (bacaJson('data-wilayah') || {})[provinsi] || [];
  sel.disabled = !provinsi;
  isiOpsi(sel, daftar, provinsi ? 'Pilih kota/kabupaten' : 'Pilih provinsi dulu');
}

function isiFilterJadwal(provinsi = '', kota = '') {
  const data = bacaJson('data-filter-jadwal');
  if (!data) return;
  isiOpsi(document.getElementById('jadwal-provinsi'), data.provinsi, 'Semua provinsi', provinsi);
  const daftarKota = provinsi ? (data.per_provinsi[provinsi] || []) : data.kota;
  isiOpsi(document.getElementById('jadwal-kota'), daftarKota, 'Semua kota/kab', kota);
}

document.addEventListener('change', (evt) => {
  const id = evt.target?.id;
  if (id === 'ssb-provinsi') isiKotaSsb(evt.target.value);
  if (id === 'jadwal-provinsi') isiFilterJadwal(evt.target.value);
});
document.addEventListener('reset', (evt) => {
  if (evt.target.id !== 'form-tambah-ssb') return;
  evt.target.querySelector('.ssb-error').hidden = true;
  setTimeout(() => isiKotaSsb(''), 0);
});

// Modal hanya ditutup kalau penyimpanan berhasil; kalau ditolak, isian tetap ada
function selesaiTambahSsb(evt, form) {
  const galat = form.querySelector('.ssb-error');
  const balasan = new DOMParser().parseFromString(evt.detail.xhr.responseText || '', 'text/html');
  const salah = balasan.querySelector('.toast-err .toast-text');
  if (evt.detail.successful && !salah) {
    form.reset();
    document.getElementById('modal-tambah-ssb').close();
    return;
  }
  galat.textContent = salah ? salah.textContent : 'Gagal menyimpan SSB.';
  galat.hidden = false;
}

// ================= MODAL JADWAL OTOMATIS =================
function updateEstimasiJadwal() {
  const el = document.getElementById('jadwal-estimasi');
  if (!el) return;
  const jml = parseInt(document.getElementById('jadwal-jumlah')?.value || '0', 10);
  const jmin = parseInt(document.getElementById('jadwal-jeda-min')?.value || '0', 10);
  const jmax = parseInt(document.getElementById('jadwal-jeda-max')?.value || '0', 10);
  if (jml > 0 && jmin > 0 && jmax >= jmin) {
    const avg = Math.round((jmin + jmax) / 2);
    const menit = Math.max(1, Math.round((jml * avg) / 60));
    const wa = document.querySelector('#form-jadwal input[name="channel"]:checked')?.value === 'wa';
    el.textContent = `Estimasi durasi: ${jml} ${wa ? 'pesan WA' : 'email'} × rata-rata ${avg} dtk ≈ ${menit} menit.`;
  } else {
    el.textContent = 'Pastikan jumlah ≥ 1 dan 5 ≤ jeda min ≤ jeda maks ≤ 3600 detik.';
  }
}

function pilihHariJadwal(mode) {
  const form = document.getElementById('form-jadwal');
  if (!form) return;
  form.querySelectorAll('input[name="hari"]').forEach((cb) => {
    const v = parseInt(cb.value, 10);
    cb.checked = mode === 'semua' ? true : v < 5;
  });
}

function bukaModalJadwal(btn) {
  const modal = document.getElementById('modal-jadwal');
  const form = document.getElementById('form-jadwal');
  const judul = document.getElementById('modal-jadwal-judul');
  if (!modal || !form) return;

  if (btn && btn.dataset.jadwal) {
    const j = JSON.parse(btn.dataset.jadwal);
    if (judul) judul.textContent = 'Edit Jadwal';
    document.getElementById('jadwal-id').value = j.id || '';
    document.getElementById('jadwal-aktif').value = j.aktif ? 'true' : 'false';
    document.getElementById('jadwal-nama').value = j.nama || '';
    document.getElementById('jadwal-jam').value = j.jam || '09:00';
    document.getElementById('jadwal-jumlah').value = j.jumlah || 50;
    document.getElementById('jadwal-jeda-min').value = j.jeda_min || 10;
    document.getElementById('jadwal-jeda-max').value = j.jeda_max || 60;
    isiFilterJadwal(j.provinsi || '', j.kota || '');
    document.getElementById('jadwal-sumber').value = j.sumber || '';
    const selTpl = document.getElementById('jadwal-template');
    selTpl.value = j.template || '';
    selTpl._sinkron?.();
    const ch = j.channel === 'wa' ? 'wa' : 'email';
    form.querySelector(`input[name="channel"][value="${ch}"]`).checked = true;
    const selWa = document.getElementById('jadwal-wa-template');
    if (selWa && j.wa_template) { selWa.value = j.wa_template; selWa._sinkron?.(); }
    ubahChannelJadwal(false);
    const tg = j.target === 'trial' ? 'trial' : 'ssb';
    form.querySelector(`input[name="target"][value="${tg}"]`).checked = true;
    ubahTargetJadwal();
    const hariSet = new Set((j.hari || []).map(Number));
    form.querySelectorAll('input[name="hari"]').forEach((cb) => {
      cb.checked = hariSet.has(parseInt(cb.value, 10));
    });
  } else {
    form.reset();
    isiFilterJadwal();
    if (judul) judul.textContent = 'Tambah Jadwal';
    document.getElementById('jadwal-id').value = '';
    document.getElementById('jadwal-aktif').value = 'true';
    pilihHariJadwal('kerja');
    ubahChannelJadwal();
    ubahTargetJadwal();
  }
  updateEstimasiJadwal();
  modal.showModal();
  document.getElementById('jadwal-nama')?.focus();
}

// Init on DOM ready
window.addEventListener('DOMContentLoaded', () => {
  updateToggleIcon();
  updateThemeButtonAria();
  syncNav();
  initCustomSelects();
  syncEditorBagian();
  window.addEventListener('resize', updateToggleIcon);
});

// ================= TABEL OPERASIONAL: pertahankan posisi scroll saat polling =================
let _antreanScroll = 0;
document.addEventListener('htmx:beforeSwap', (evt) => {
  if (!evt.detail.target || evt.detail.target.id !== 'antrean') return;
  const el = evt.detail.target.querySelector('.tablewrap');
  _antreanScroll = el ? el.scrollTop : 0;
});
document.addEventListener('htmx:afterSwap', (evt) => {
  if (!evt.detail.target || evt.detail.target.id !== 'antrean') return;
  const el = evt.detail.target.querySelector('.tablewrap');
  if (el) el.scrollTop = _antreanScroll;
});

// ================= BLAST WA: editor pesan =================
function hitungWa(el) {
  const out = document.getElementById('wa-hitung');
  if (out && el) out.textContent = el.value.length;
}

function _ubahTeksWa(fn) {
  const ta = document.getElementById('wa-teks');
  if (!ta) return;
  const a = ta.selectionStart, b = ta.selectionEnd;
  const [sisip, posA, posB] = fn(ta.value.slice(a, b));
  ta.setRangeText(sisip, a, b, 'end');
  ta.focus();
  ta.setSelectionRange(a + posA, a + posB);
  hitungWa(ta);
  ta.dispatchEvent(new Event('input', { bubbles: true }));
}

function sisipTokenWa(nama) {
  const t = '{' + nama + '}';
  _ubahTeksWa(() => [t, t.length, t.length]);
}

function bungkusWa(tanda) {
  _ubahTeksWa((pilih) => {
    const isi = pilih || 'teks';
    // Tanpa seleksi: pilih kata contoh agar langsung bisa diketik ulang
    return [tanda + isi + tanda, tanda.length, tanda.length + isi.length];
  });
}

// Jadwal: tukar template, batas jumlah, dan jeda default sesuai channel (email / WA)
function ubahChannelJadwal(isiDefault = true) {
  const form = document.getElementById('form-jadwal');
  if (!form) return;
  const wa = form.querySelector('input[name="channel"]:checked')?.value === 'wa';
  const blokEmail = document.getElementById('jadwal-template-email');
  const blokWa = document.getElementById('jadwal-template-wa');
  blokEmail.hidden = wa;
  blokWa.hidden = !wa;
  // Pendaftar trial hanya lewat email: pilihan Penerima disembunyikan untuk WhatsApp (kembali ke SSB).
  const blokTarget = document.getElementById('jadwal-target');
  if (blokTarget) {
    blokTarget.hidden = wa;
    if (wa) {
      const ssb = form.querySelector('input[name="target"][value="ssb"]');
      if (ssb) ssb.checked = true;
      ubahTargetJadwal();
    }
  }
  const aktif = wa ? blokWa : blokEmail;
  const jumlah = document.getElementById('jadwal-jumlah');
  jumlah.max = aktif.dataset.maks;
  document.getElementById('jadwal-jumlah-maks').textContent = aktif.dataset.maks;
  if (isiDefault) {
    if (parseInt(jumlah.value, 10) > parseInt(aktif.dataset.maks, 10)) jumlah.value = aktif.dataset.maks;
    document.getElementById('jadwal-jeda-min').value = aktif.dataset.jedaMin;
    document.getElementById('jadwal-jeda-max').value = aktif.dataset.jedaMax;
  }
  updateEstimasiJadwal();
}

// Penerima jadwal: SSB (pakai filter provinsi/kota/sumber) atau pendaftar trial (tanpa filter).
function ubahTargetJadwal() {
  const form = document.getElementById('form-jadwal');
  if (!form) return;
  const trial = form.querySelector('input[name="target"]:checked')?.value === 'trial';
  const filter = document.getElementById('jadwal-filter-ssb');
  const info = document.getElementById('jadwal-target-info');
  if (filter) filter.hidden = trial;
  if (info) info.hidden = !trial;
}

// Dipakai filter hx-trigger: jangan polling saat dialog konfirmasi terbuka.
// (Selector berkurung siku di dalam filter [...] membuat htmx gagal parse.)
function modalTerbuka() {
  return !!document.querySelector('dialog[open]');
}

// Halaman Preview Email: tinggi iframe mengikuti isi email (satu scroll saja) + mode Desktop/Mobile
// Tidak memakai atribut onload di iframe: atribut itu tidak jalan saat htmx mengganti .content.
function pasPratinjau(frame) {
  try {
    const doc = frame.contentDocument;
    if (!doc || !doc.body) return;
    frame.style.height = '0px'; // ukur ulang dari nol supaya bisa mengecil saat lebar berubah
    frame.style.height = Math.max(doc.documentElement.scrollHeight, doc.body.scrollHeight) + 'px';
  } catch (e) { /* bukan same-origin: biarkan tinggi bawaan */ }
}

function pantauPratinjau(frame) {
  pasPratinjau(frame);
  let doc;
  try { doc = frame.contentDocument; } catch (e) { return; }
  if (!doc || !doc.body || doc.body.dataset.dipantau) return;
  doc.body.dataset.dipantau = '1';
  // Isi email bisa bertambah tinggi setelah load (font web, gambar): ikuti terus
  if (window.ResizeObserver) new ResizeObserver(() => pasPratinjau(frame)).observe(doc.body);
  if (doc.fonts && doc.fonts.ready) doc.fonts.ready.then(() => pasPratinjau(frame));
}

// 'load' tidak bubble, tapi bisa ditangkap di fase capture: berlaku juga untuk iframe hasil swap htmx
document.addEventListener('load', (evt) => {
  if (evt.target && evt.target.id === 'pratinjau-iframe') pantauPratinjau(evt.target);
}, true);

// Jaga-jaga: iframe sudah selesai dimuat sebelum listener di atas sempat menangkapnya
function cekPratinjau() {
  const frame = document.getElementById('pratinjau-iframe');
  if (!frame) return;
  try {
    if (frame.contentDocument && frame.contentDocument.readyState === 'complete' &&
        frame.contentDocument.location.href !== 'about:blank') pantauPratinjau(frame);
  } catch (e) { /* abaikan */ }
}
document.addEventListener('DOMContentLoaded', cekPratinjau);
document.body && document.body.addEventListener('htmx:afterSettle', cekPratinjau);

document.addEventListener('change', (evt) => {
  const el = evt.target;
  if (!el || el.name !== 'pratinjau-mode') return;
  const canvas = document.getElementById('pratinjau-canvas');
  const frame = document.getElementById('pratinjau-iframe');
  if (!canvas || !frame) return;
  canvas.dataset.mode = el.value;
  setTimeout(() => pasPratinjau(frame), 260); // tunggu transisi lebar selesai
});

window.addEventListener('resize', () => {
  const frame = document.getElementById('pratinjau-iframe');
  if (frame) pasPratinjau(frame);
});

// ---------- Rolling template WA ----------
function hitungRollingWa(list) {
  var box = list.closest('.wa-rolling');
  box.querySelector('.wa-rolling-n').textContent = list.querySelectorAll('input:checked').length;
}
function pilihRollingWa(btn, pilih) {
  var list = btn.closest('.wa-rolling').querySelector('.wa-rolling-list');
  list.querySelectorAll('input[type=checkbox]').forEach(function (c) { c.checked = pilih; });
  hitungRollingWa(list);
}
