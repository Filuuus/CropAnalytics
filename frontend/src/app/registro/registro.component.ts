import { ChangeDetectionStrategy, Component, computed, inject, signal } from '@angular/core';
import { DatePipe, DecimalPipe } from '@angular/common';
import { HttpClient } from '@angular/common/http';
import { FormControl, FormGroup, ReactiveFormsModule } from '@angular/forms';

import { environment } from '../../environments/environment';
import { AuthService } from '../auth/services/auth.service';
import { Header } from '../shared/components/header/Header';

const LAB = ['ms', 'pc', 'gc', 'cen', 'fdn', 'cnf', 'rms', 'rmf', 'pem', 'pff', 'dff', 'ucaff', 'npc', 'ppc'] as const;
const CICLO = ['year', 'condicion', 'fecha_siembra', 'fecha_cosecha', 'hibrido', 'terreno'] as const;
const POR_PAGINA = 50;

type CampoLab = (typeof LAB)[number];

export interface CicloRegistro {
  id: number;
  terreno: number;
  hibrido: number;
  year: number;
  fecha_siembra: string | null;
  fecha_cosecha: string | null;
  condicion: 'Riego' | 'Temporal';
  hibrido_nombre: string;
  hibrido_marca: string | null;
  terreno_municipio: string;
  terreno_estado: string;
  leche_ha: number | null;
  laboratorio_info: (Record<CampoLab, number | null> & { metodologia: string | null }) | null;
}

export interface CambioRegistro {
  id: number;
  campo: string;
  valor_anterior: string | null;
  valor_nuevo: string | null;
  usuario: string | null;
  fecha: string;
}

@Component({
  selector: 'app-registro',
  imports: [Header, ReactiveFormsModule, DecimalPipe, DatePipe],
  templateUrl: './registro.component.html',
  changeDetection: ChangeDetectionStrategy.OnPush,
})
export class RegistroComponent {
  private readonly http = inject(HttpClient);
  private readonly auth = inject(AuthService);
  private readonly url = `${environment.apiUrl}/ciclos/`;

  readonly lab = LAB;
  readonly puedeEditar = computed(() => this.auth.hasAnyRole(['JEFE', 'SADMIN']));

  readonly ciclos = signal<CicloRegistro[]>([]);
  readonly cargando = signal(true);
  readonly error = signal('');
  readonly mensaje = signal('');

  readonly busqueda = signal('');
  readonly anio = signal('');
  readonly condicion = signal('');
  readonly pagina = signal(0);

  readonly seleccionado = signal<CicloRegistro | null>(null);
  readonly cambios = signal<CambioRegistro[]>([]);
  readonly guardando = signal(false);

  readonly anios = computed(() => [...new Set(this.ciclos().map(c => c.year))].sort((a, b) => b - a));
  readonly hibridos = computed(() => this.opciones(c => [c.hibrido, [c.hibrido_marca, c.hibrido_nombre].filter(Boolean).join(' – ')]));
  readonly terrenos = computed(() => this.opciones(c => [c.terreno, `#${c.terreno} · ${c.terreno_municipio}`]));

  readonly filtrados = computed(() => {
    const q = this.busqueda().trim().toLowerCase();
    const anio = this.anio();
    const cond = this.condicion();
    return this.ciclos().filter(c =>
      (!anio || String(c.year) === anio) &&
      (!cond || c.condicion === cond) &&
      (!q || `${c.id} ${c.hibrido_marca ?? ''} ${c.hibrido_nombre} ${c.terreno_municipio}`.toLowerCase().includes(q)));
  });
  readonly paginas = computed(() => Math.max(1, Math.ceil(this.filtrados().length / POR_PAGINA)));
  readonly visibles = computed(() => this.filtrados().slice(this.pagina() * POR_PAGINA, (this.pagina() + 1) * POR_PAGINA));

  readonly form = new FormGroup({
    ...Object.fromEntries(CICLO.map(k => [k, new FormControl<string | number | null>(null)])),
    laboratorio: new FormGroup(Object.fromEntries(LAB.map(k => [k, new FormControl<number | null>(null)]))),
  });

  constructor() {
    this.http.get<CicloRegistro[]>(this.url).subscribe({
      next: data => {
        this.ciclos.set([...data].sort((a, b) => b.year - a.year || a.id - b.id));
        this.cargando.set(false);
      },
      error: () => {
        this.error.set('No se pudo cargar el registro.');
        this.cargando.set(false);
      },
    });
  }

  filtrar(filtro: 'busqueda' | 'anio' | 'condicion', valor: string): void {
    this[filtro].set(valor);
    this.pagina.set(0);
  }

  irA(pagina: number): void {
    this.pagina.set(Math.min(Math.max(pagina, 0), this.paginas() - 1));
  }

  abrir(ciclo: CicloRegistro): void {
    this.seleccionado.set(ciclo);
    this.mensaje.set('');
    this.error.set('');
    this.cambios.set([]);
    this.form.reset(this.valoresDe(ciclo));
    if (this.puedeEditar()) {
      this.http.get<CambioRegistro[]>(`${this.url}${ciclo.id}/cambios/`).subscribe(c => this.cambios.set(c));
    }
  }

  cerrar(): void {
    this.seleccionado.set(null);
  }

  guardar(): void {
    const ciclo = this.seleccionado();
    if (!ciclo || this.guardando()) return;
    const cuerpo = this.diferencias(ciclo);
    if (!Object.keys(cuerpo).length) {
      this.mensaje.set('No hay cambios que guardar.');
      return;
    }
    this.guardando.set(true);
    this.error.set('');
    this.http.patch<CicloRegistro>(`${this.url}${ciclo.id}/`, cuerpo).subscribe({
      next: actualizado => {
        this.ciclos.update(lista => lista.map(c => (c.id === actualizado.id ? actualizado : c)));
        this.guardando.set(false);
        this.abrir(actualizado);
        this.mensaje.set('Cambios guardados.');
      },
      error: err => {
        this.guardando.set(false);
        this.error.set(`No se guardó: ${JSON.stringify(err?.error ?? 'error desconocido')}`);
      },
    });
  }

  private valoresDe(c: CicloRegistro) {
    return {
      year: c.year, condicion: c.condicion, fecha_siembra: c.fecha_siembra, fecha_cosecha: c.fecha_cosecha,
      hibrido: c.hibrido, terreno: c.terreno,
      laboratorio: Object.fromEntries(LAB.map(k => [k, c.laboratorio_info?.[k] ?? null])),
    };
  }

  // Envía solo lo que cambió; el backend registra cada campo en la bitácora.
  private diferencias(c: CicloRegistro): Record<string, unknown> {
    const antes = this.valoresDe(c);
    const ahora = this.form.getRawValue() as typeof antes;
    const vacio = (v: unknown) => (v === '' || v === undefined ? null : v);
    const cuerpo: Record<string, unknown> = {};
    for (const k of CICLO) {
      if (vacio(ahora[k]) !== vacio(antes[k])) cuerpo[k] = vacio(ahora[k]);
    }
    const lab: Record<string, unknown> = {};
    for (const k of LAB) {
      if (vacio(ahora.laboratorio[k]) !== vacio(antes.laboratorio[k])) lab[k] = vacio(ahora.laboratorio[k]);
    }
    if (Object.keys(lab).length) cuerpo['laboratorio'] = lab;
    return cuerpo;
  }

  private opciones(par: (c: CicloRegistro) => [number, string]): { id: number; nombre: string }[] {
    const mapa = new Map(this.ciclos().map(par));
    return [...mapa].map(([id, nombre]) => ({ id, nombre })).sort((a, b) => a.nombre.localeCompare(b.nombre));
  }
}
