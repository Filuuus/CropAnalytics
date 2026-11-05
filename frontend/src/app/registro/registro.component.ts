import { ChangeDetectionStrategy, Component, computed, inject, signal } from '@angular/core';
import { DatePipe, DecimalPipe, NgTemplateOutlet } from '@angular/common';
import { HttpClient } from '@angular/common/http';
import { FormControl, FormGroup, ReactiveFormsModule } from '@angular/forms';

import { environment } from '../../environments/environment';
import { AuthService } from '../auth/services/auth.service';
import { Header } from '../shared/components/header/Header';

const LAB = ['ms', 'pc', 'gc', 'cen', 'fdn', 'cnf', 'rms', 'rmf', 'pem', 'pff', 'dff', 'ucaff', 'npc', 'ppc'] as const;
const CICLO = ['year', 'condicion', 'fecha_siembra', 'fecha_cosecha', 'hibrido', 'terreno'] as const;
const POR_PAGINA = 50;

type CampoLab = (typeof LAB)[number];
export type Columna = 'id' | 'year' | 'terreno_municipio' | 'hibrido_nombre' | 'condicion' | 'ms' | 'pc' | 'fdn' | 'rms' | 'leche_ha';
export type Agrupacion = '' | 'year' | 'terreno_municipio' | 'hibrido' | 'condicion';
type Valor = number | string | null;

// Columnas numéricas que se promedian en la fila de cada grupo.
const PROMEDIOS = ['ms', 'pc', 'fdn', 'rms', 'leche_ha'] as const;

export interface Grupo {
  clave: string;
  etiqueta: string;
  filas: CicloRegistro[];
  promedios: Record<(typeof PROMEDIOS)[number], number | null>;
}

export function valor(c: CicloRegistro, col: Columna): Valor {
  if (col === 'ms' || col === 'pc' || col === 'fdn' || col === 'rms') return c.laboratorio_info?.[col] ?? null;
  return c[col];
}

// Vacíos siempre al final, sin importar la dirección.
export function comparar(a: Valor, b: Valor, dir: 1 | -1): number {
  if (a === null || b === null) return a === b ? 0 : a === null ? 1 : -1;
  return (typeof a === 'number' && typeof b === 'number' ? a - b : String(a).localeCompare(String(b), 'es')) * dir;
}

const COLUMNA_DE: Record<Exclude<Agrupacion, ''>, Columna> = {
  year: 'year', terreno_municipio: 'terreno_municipio', hibrido: 'hibrido_nombre', condicion: 'condicion',
};

function clave(c: CicloRegistro, g: Exclude<Agrupacion, ''>): [string, string] {
  if (g === 'hibrido') return [String(c.hibrido), [c.hibrido_nombre, c.hibrido_marca].filter(Boolean).join(' · ')];
  return [String(c[g]), String(c[g])];
}

export function agrupar(filas: CicloRegistro[], g: Exclude<Agrupacion, ''>, col: Columna, dir: 1 | -1): Grupo[] {
  const mapa = new Map<string, Grupo>();
  for (const c of filas) {
    const [k, etiqueta] = clave(c, g);
    if (!mapa.has(k)) mapa.set(k, { clave: k, etiqueta, filas: [], promedios: {} as Grupo['promedios'] });
    mapa.get(k)!.filas.push(c);
  }
  const grupos = [...mapa.values()];
  for (const grupo of grupos) {
    for (const p of PROMEDIOS) {
      const v = grupo.filas.map(c => valor(c, p)).filter((x): x is number => typeof x === 'number');
      grupo.promedios[p] = v.length ? v.reduce((a, b) => a + b, 0) / v.length : null;
    }
  }
  // Ordenar por una columna promediada ordena los grupos por su promedio; por la columna
  // del grupo, por su etiqueta en esa dirección; por cualquier otra, la etiqueta de A a Z.
  const promedio = (PROMEDIOS as readonly string[]).includes(col) ? (col as (typeof PROMEDIOS)[number]) : null;
  const propia = COLUMNA_DE[g] === col;
  const llave = (x: Grupo): Valor => (promedio ? x.promedios[promedio] : g === 'year' ? Number(x.clave) : x.etiqueta);
  return grupos.sort((a, b) => comparar(llave(a), llave(b), promedio || propia ? dir : 1));
}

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
  imports: [Header, ReactiveFormsModule, DecimalPipe, DatePipe, NgTemplateOutlet],
  templateUrl: './registro.component.html',
  changeDetection: ChangeDetectionStrategy.OnPush,
})
export class RegistroComponent {
  private readonly http = inject(HttpClient);
  private readonly auth = inject(AuthService);
  private readonly url = `${environment.apiUrl}/ciclos/`;

  readonly lab = LAB;
  readonly encabezados: { col: Columna; label: string; num: boolean }[] = [
    { col: 'id', label: 'ID', num: false },
    { col: 'year', label: 'Año', num: false },
    { col: 'terreno_municipio', label: 'Municipio', num: false },
    { col: 'hibrido_nombre', label: 'Híbrido', num: false },
    { col: 'condicion', label: 'Condición', num: false },
    { col: 'ms', label: 'MS', num: true },
    { col: 'pc', label: 'PC', num: true },
    { col: 'fdn', label: 'FDN', num: true },
    { col: 'rms', label: 'RMS', num: true },
    { col: 'leche_ha', label: 'Leche/ha', num: true },
  ];
  readonly puedeEditar = computed(() => this.auth.hasAnyRole(['JEFE', 'SADMIN']));

  readonly ciclos = signal<CicloRegistro[]>([]);
  readonly cargando = signal(true);
  readonly error = signal('');
  readonly mensaje = signal('');

  readonly busqueda = signal('');
  readonly anio = signal('');
  readonly condicion = signal('');
  readonly pagina = signal(0);
  readonly orden = signal<{ col: Columna; dir: 1 | -1 }>({ col: 'year', dir: -1 });
  readonly agrupacion = signal<Agrupacion>('');
  readonly abiertos = signal(new Set<string>());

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
  readonly ordenados = computed(() => {
    const { col, dir } = this.orden();
    return [...this.filtrados()].sort((a, b) => comparar(valor(a, col), valor(b, col), dir) || a.id - b.id);
  });
  readonly grupos = computed(() => {
    const g = this.agrupacion();
    return g ? agrupar(this.ordenados(), g, this.orden().col, this.orden().dir) : [];
  });
  // Agrupado, se pagina por grupos; sin agrupar, por ciclos.
  private readonly total = computed(() => (this.agrupacion() ? this.grupos().length : this.ordenados().length));
  readonly paginas = computed(() => Math.max(1, Math.ceil(this.total() / POR_PAGINA)));
  readonly visibles = computed(() => this.ordenados().slice(this.pagina() * POR_PAGINA, (this.pagina() + 1) * POR_PAGINA));
  readonly gruposVisibles = computed(() => this.grupos().slice(this.pagina() * POR_PAGINA, (this.pagina() + 1) * POR_PAGINA));

  readonly form = new FormGroup({
    ...Object.fromEntries(CICLO.map(k => [k, new FormControl<string | number | null>(null)])),
    laboratorio: new FormGroup(Object.fromEntries(LAB.map(k => [k, new FormControl<number | null>(null)]))),
  });

  constructor() {
    this.http.get<CicloRegistro[]>(this.url).subscribe({
      next: data => {
        this.ciclos.set(data);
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

  ordenar(col: Columna): void {
    const { col: actual, dir } = this.orden();
    const numerica = col !== 'terreno_municipio' && col !== 'hibrido_nombre' && col !== 'condicion';
    // Primer clic: numéricas de mayor a menor, texto de A a Z.
    this.orden.set({ col, dir: actual === col ? (dir === 1 ? -1 : 1) : numerica ? -1 : 1 });
    this.pagina.set(0);
  }

  ariaSort(col: Columna): 'ascending' | 'descending' | 'none' {
    const { col: actual, dir } = this.orden();
    return actual !== col ? 'none' : dir === 1 ? 'ascending' : 'descending';
  }

  agruparPor(g: string): void {
    this.agrupacion.set(g as Agrupacion);
    this.abiertos.set(new Set());
    this.pagina.set(0);
  }

  alternar(clave: string): void {
    this.abiertos.update(s => {
      const nuevo = new Set(s);
      if (!nuevo.delete(clave)) nuevo.add(clave);
      return nuevo;
    });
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
