import {
  AfterViewInit,
  ChangeDetectorRef,
  Component,
  inject,
  OnDestroy,
  OnInit,
} from '@angular/core';
import { CommonModule } from '@angular/common';
import { ReactiveFormsModule, FormBuilder, FormGroup, Validators } from '@angular/forms';
import { RouterLink } from '@angular/router';
import * as L from 'leaflet';

import { ApiService } from '../services/api.service';
import { Header } from '../shared/components/header/Header';
import { Footer } from '../shared/components/footer/Footer';
import { NombreHibridoPipe } from '../shared/pipes/nombre-hibrido.pipe';

@Component({
  selector: 'app-soil-analysis',
  standalone: true,
  imports: [CommonModule, ReactiveFormsModule, RouterLink, Header, Footer, NombreHibridoPipe],
  templateUrl: './soil-analysis.component.html',
  styleUrls: ['./soil-analysis.component.css'],
})
export class SoilAnalysisComponent implements OnInit, AfterViewInit, OnDestroy {
  private fb = inject(FormBuilder);
  private api = inject(ApiService);
  private cdr = inject(ChangeDetectorRef);

  // ── Map ──────────────────────────────────────────────────────────────────
  private map: L.Map | null = null;
  private pinMarker: L.Marker | null = null;
  private resultLayer: L.LayerGroup | null = null;

  // ── State ─────────────────────────────────────────────────────────────────
  loading = false;
  error: string | null = null;
  result: any = null;
  selectedHybridIdx = 0;
  selectedScenario = 'venta';

  // ── Form ──────────────────────────────────────────────────────────────────
  form: FormGroup = this.fb.group({
    lat: [null, [Validators.required, Validators.min(-90), Validators.max(90)]],
    lon: [null, [Validators.required, Validators.min(-180), Validators.max(180)]],
    extension_ha: [1, [Validators.required, Validators.min(0.01)]],
    precio_leche: [10.50, [Validators.required, Validators.min(0.01)]],
    precio_ensilaje: [2800, [Validators.required, Validators.min(0)]],
    costo_produccion: [1800, [Validators.required, Validators.min(0)]],
    costo_transporte: [150, [Validators.required, Validators.min(0)]],
  });

  ngOnInit(): void {
    // Fix Leaflet default icon
    const iconDefault = L.icon({
      iconRetinaUrl: 'marker-icon-2x.png',
      iconUrl: 'marker-icon.png',
      shadowUrl: 'marker-shadow.png',
      iconSize: [25, 41],
      iconAnchor: [12, 41],
      popupAnchor: [1, -34],
      shadowSize: [41, 41],
    });
    L.Marker.prototype.options.icon = iconDefault;
  }

  ngAfterViewInit(): void {
    setTimeout(() => {
      this.initMap();
    }, 120);
  }

  ngOnDestroy(): void {
    this.map?.remove();
    this.map = null;
  }

  // ── Map init ──────────────────────────────────────────────────────────────
  private initMap(): void {
    const el = document.getElementById('sa-map');
    if (!el) return;

    this.map = L.map('sa-map', {
      center: [20.85, -102.7],
      zoom: 9,
      scrollWheelZoom: true,
    });

    L.tileLayer('https://{s}.tile.openstreetmap.org/{z}/{x}/{y}.png', {
      maxZoom: 17,
      attribution: '© OpenStreetMap',
    }).addTo(this.map);

    this.resultLayer = L.layerGroup().addTo(this.map);

    // Drop pin on click
    this.map.on('click', (e: L.LeafletMouseEvent) => {
      this.setPin(e.latlng.lat, e.latlng.lng);
    });

    setTimeout(() => this.map?.invalidateSize(), 200);
  }

  private setPin(lat: number, lon: number): void {
    const rounded = (v: number) => Math.round(v * 1e6) / 1e6;
    this.form.patchValue({ lat: rounded(lat), lon: rounded(lon) });

    const pinIcon = L.divIcon({
      className: '',
      html: `<div class="sa-pin">📍</div>`,
      iconSize: [32, 32],
      iconAnchor: [16, 32],
    });

    if (this.pinMarker) {
      this.pinMarker.setLatLng([lat, lon]);
    } else {
      this.pinMarker = L.marker([lat, lon], { icon: pinIcon }).addTo(this.map!);
    }
    this.pinMarker.bindPopup(`Lat: ${rounded(lat)}, Lon: ${rounded(lon)}`).openPopup();
    this.cdr.detectChanges();
  }

  /** Celda SMAP de 9 km del punto y ensayos usados para el ranking. */
  private drawResult(res: any): void {
    const layer = this.resultLayer;
    if (!layer) return;
    layer.clearLayers();
    if (res.celda?.limites) {
      L.rectangle(res.celda.limites, { color: '#0d9488', weight: 2, fillOpacity: 0.12 })
        .bindTooltip(`Celda SMAP 9 km · ${res.celda.id}`)
        .addTo(layer);
    }
    for (const e of res.ensayos ?? []) {
      L.circleMarker([e.lat, e.lon], {
        radius: 7, fillColor: '#3b82f6', color: '#1d4ed8', weight: 2, fillOpacity: 0.5,
      }).bindTooltip(`Ensayo: ${e.municipio} · ${e.km} km`, { direction: 'top' }).addTo(layer);
    }
  }

  // ── Submit ─────────────────────────────────────────────────────────────────
  submit(): void {
    if (this.form.invalid) {
      this.form.markAllAsTouched();
      return;
    }
    this.loading = true;
    this.error = null;
    this.result = null;
    this.selectedHybridIdx = 0;

    const v = this.form.value;
    this.api.recomendacionHumedad({
      lat: v.lat,
      lon: v.lon,
      extension_ha: v.extension_ha,
      precio_ensilaje: v.precio_ensilaje,
      precio_leche: v.precio_leche,
      costo_produccion: v.costo_produccion,
      costo_transporte: v.costo_transporte,
    }).subscribe({
      next: (res: any) => {
        this.result = res;
        this.loading = false;
        this.drawResult(res);
        this.cdr.detectChanges();
      },
      error: (err: any) => {
        this.error = err.error?.detail || 'Error al procesar la solicitud.';
        this.loading = false;
        this.cdr.detectChanges();
      },
    });
  }

  reset(): void {
    this.form.reset({
      lat: null, lon: null,
      extension_ha: 1,
      precio_leche: 10.50, precio_ensilaje: 2800,
      costo_produccion: 1800, costo_transporte: 150,
    });
    this.result = null;
    this.error = null;
    this.pinMarker?.remove();
    this.pinMarker = null;
    this.resultLayer?.clearLayers();
    this.cdr.detectChanges();
  }

  // ── Getters ────────────────────────────────────────────────────────────────
  get ranking(): any[] { return this.result?.ranking ?? []; }
  get selectedHybrid(): any { return this.ranking[this.selectedHybridIdx] ?? null; }
  get panorama(): any { return this.result?.panorama ?? null; }
  get extensionHa(): number { return this.form.get('extension_ha')?.value ?? 1; }
  get precioLeche(): number { return this.form.get('precio_leche')?.value ?? 10.50; }

  /** Bandas P10-P90 y mediana del índice (0-100) como rutas SVG de 366 × 100. */
  get curva(): { banda: string; mediana: string; hoy: number; inicio: number | null } | null {
    const b = this.panorama?.bandas;
    if (!b?.p50?.length) return null;
    const pts = (serie: number[]) => serie.map((v, i) => `${i},${(100 - v).toFixed(1)}`);
    const doy = (d: Date) => Math.floor((d.getTime() - new Date(d.getFullYear(), 0, 0).getTime()) / 86400000);
    const mmdd = this.panorama.inicio_lluvias?.mediana;
    return {
      banda: `M${pts(b.p90).join(' L')} L${pts(b.p10).reverse().join(' L')} Z`,
      mediana: `M${pts(b.p50).join(' L')}`,
      hoy: doy(new Date()) - 1,
      inicio: mmdd ? doy(new Date(2023, +mmdd.slice(0, 2) - 1, +mmdd.slice(3))) - 1 : null,
    };
  }

  /** 'MM-DD' → '17 jun'. */
  fecha(mmdd: string | null): string {
    if (!mmdd) return '—';
    const [m, d] = mmdd.split('-').map(Number);
    return `${d} ${['ene', 'feb', 'mar', 'abr', 'may', 'jun', 'jul', 'ago', 'sep', 'oct', 'nov', 'dic'][m - 1]}`;
  }

  /** 12.4 → '+12%', -8 → '-8%'. */
  pct(x: number): string {
    const r = Math.round(x);
    return `${r > 0 ? '+' : ''}${r}%`;
  }

  confidenceClass(c: any): string {
    const map: Record<string, string> = {
      green: 'bg-emerald-50 dark:bg-emerald-950/20 border-emerald-400',
      blue: 'bg-blue-50 dark:bg-blue-950/20 border-blue-400',
      yellow: 'bg-amber-50 dark:bg-amber-950/20 border-amber-400',
      red: 'bg-rose-50 dark:bg-rose-950/20 border-rose-400',
    };
    return map[c?.color_indicador] ?? 'bg-slate-50 border-slate-200';
  }

  confidenceTextClass(c: any): string {
    const map: Record<string, string> = {
      green: 'text-emerald-700 dark:text-emerald-300',
      blue: 'text-blue-700 dark:text-blue-300',
      yellow: 'text-amber-700 dark:text-amber-300',
      red: 'text-rose-700 dark:text-rose-300',
    };
    return map[c?.color_indicador] ?? 'text-slate-700';
  }

  scenarioName(s: string): string {
    return ({ venta: 'Vender ensilaje', uso_propio: 'Usar en lechería', compra: 'Comprar ensilaje' } as any)[s] ?? s;
  }
}
