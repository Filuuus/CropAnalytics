import { ChangeDetectionStrategy, Component, computed, inject, signal } from '@angular/core';
import { DecimalPipe } from '@angular/common';
import { HttpClient, HttpErrorResponse } from '@angular/common/http';
import { Router } from '@angular/router';
import { FormControl, FormGroup, ReactiveFormsModule, Validators } from '@angular/forms';
import { toSignal } from '@angular/core/rxjs-interop';

import { environment } from '../../../environments/environment';
import { Header } from '../../shared/components/header/Header';
import { Footer } from '../../shared/components/footer/Footer';
import { AuthService } from '../../auth/services/auth.service';

interface Terreno {
  id: number;
  latitud_gps: number;
  longitud_gps: number;
  altitud: number | null;
  municipio_info: { id: number; nombre: string; estado_nombre: string };
}

interface CicloGuardado {
  id: number;
  hibrido_nombre: string;
  terreno_municipio: string;
  year: number;
  leche_ha: number | null;
}

// Entradas de MILK2024 y rendimientos; los demás campos de laboratorio se corrigen en /registro.
export const CAMPOS_LAB = [
  { key: 'rms', label: 'Rendimiento de materia seca (t/ha)' },
  { key: 'rmf', label: 'Rendimiento de materia fresca (t/ha)' },
  { key: 'ms', label: 'Materia seca (%)' },
  { key: 'pc', label: 'Proteína cruda (%)' },
  { key: 'gc', label: 'Grasa cruda (%)' },
  { key: 'cen', label: 'Cenizas (%)' },
  { key: 'fdn', label: 'FDN (%)' },
  { key: 'cnf', label: 'CNF (%)' },
] as const;

@Component({
  selector: 'app-investigador',
  standalone: true,
  imports: [ReactiveFormsModule, DecimalPipe, Header, Footer],
  templateUrl: './investigador.component.html',
  styleUrls: ['../styles_upload.css'],
  changeDetection: ChangeDetectionStrategy.OnPush,
})
export class InvestigadorComponent {
  private readonly http = inject(HttpClient);
  private readonly router = inject(Router);
  readonly authService = inject(AuthService);

  readonly camposLab = CAMPOS_LAB;
  readonly terrenos = toSignal(this.http.get<Terreno[]>(`${environment.apiUrl}/terrenos/`), { initialValue: [] });
  readonly hibridos = toSignal(this.http.get<{ hibrido_nombre: string }[]>(`${environment.apiUrl}/ciclos/`), { initialValue: [] });
  readonly nombresHibrido = computed(() => [...new Set(this.hibridos().map(c => c.hibrido_nombre))].sort());

  readonly municipios = computed(() => {
    const vistos = new Map<number, string>();
    for (const t of this.terrenos()) vistos.set(t.municipio_info.id, t.municipio_info.nombre);
    return [...vistos].map(([id, nombre]) => ({ id, nombre })).sort((a, b) => a.nombre.localeCompare(b.nombre));
  });
  readonly municipio = signal<number | null>(null);
  readonly terrenosMunicipio = computed(() => this.terrenos().filter(t => t.municipio_info.id === this.municipio()));

  readonly guardando = signal(false);
  readonly error = signal('');
  readonly guardado = signal<CicloGuardado | null>(null);

  readonly archivo = signal<File | null>(null);
  readonly importando = signal(false);
  readonly importe = signal<{ creados: number; omitidos: number } | null>(null);
  readonly errorImporte = signal('');

  readonly form = new FormGroup({
    terreno: new FormControl<number | null>(null, Validators.required),
    hibrido_nombre: new FormControl('', { nonNullable: true, validators: [Validators.required, Validators.maxLength(100)] }),
    hibrido_marca: new FormControl('', { nonNullable: true }),
    year: new FormControl<number | null>(new Date().getFullYear(), [Validators.required, Validators.min(2000), Validators.max(2100)]),
    condicion: new FormControl('', { nonNullable: true, validators: Validators.required }),
    fecha_siembra: new FormControl<string | null>(null),
    fecha_cosecha: new FormControl<string | null>(null),
    laboratorio: new FormGroup(Object.fromEntries(
      CAMPOS_LAB.map(c => [c.key, new FormControl<number | null>(null, Validators.min(0))]),
    )),
  });

  elegirMunicipio(valor: string) {
    this.municipio.set(valor ? Number(valor) : null);
    this.form.controls.terreno.setValue(null);
  }

  switchToJefe() {
    this.router.navigate(['/captura/jefe']);
  }

  invalido(campo: string): boolean {
    const control = this.form.get(campo);
    return !!control && control.invalid && control.touched;
  }

  limpiar() {
    this.form.reset({ year: new Date().getFullYear() });
    this.municipio.set(null);
    this.error.set('');
  }

  submit() {
    if (this.form.invalid) {
      this.form.markAllAsTouched();
      return;
    }
    const v = this.form.getRawValue();
    const cuerpo = { ...v, fecha_siembra: v.fecha_siembra || null, fecha_cosecha: v.fecha_cosecha || null };
    this.guardando.set(true);
    this.error.set('');
    this.guardado.set(null);
    this.http.post<CicloGuardado>(`${environment.apiUrl}/ciclos/`, cuerpo).subscribe({
      next: ciclo => {
        this.guardando.set(false);
        this.guardado.set(ciclo);
        this.limpiar();
      },
      error: (e: HttpErrorResponse) => {
        this.guardando.set(false);
        this.error.set(this.mensajeError(e));
      },
    });
  }

  elegirArchivo(input: HTMLInputElement) {
    this.archivo.set(input.files?.[0] ?? null);
    this.importe.set(null);
    this.errorImporte.set('');
  }

  importar(input: HTMLInputElement) {
    const archivo = this.archivo();
    if (!archivo) return;
    const datos = new FormData();
    datos.append('archivo', archivo);
    this.importando.set(true);
    this.importe.set(null);
    this.errorImporte.set('');
    this.http.post<{ creados: number; omitidos: number }>(`${environment.apiUrl}/ciclos/importar/`, datos).subscribe({
      next: r => {
        this.importando.set(false);
        this.importe.set(r);
        this.archivo.set(null);
        input.value = '';
      },
      error: (e: HttpErrorResponse) => {
        this.importando.set(false);
        const filas = e.error?.errores as { fila: number; errores: unknown }[] | undefined;
        this.errorImporte.set(filas?.length
          ? 'No se cargó ninguna fila. ' + filas.slice(0, 5).map(f => `Fila ${f.fila}: ${JSON.stringify(f.errores)}`).join(' · ')
          : this.mensajeError(e));
      },
    });
  }

  private mensajeError(e: HttpErrorResponse): string {
    if (e.status === 0) return 'No hay conexión con el servidor.';
    if (e.status === 401 || e.status === 403) return 'Tu sesión no tiene permiso para capturar registros.';
    if (e.status === 400 && e.error && typeof e.error === 'object') {
      return Object.entries(e.error).map(([campo, msg]) => `${campo}: ${JSON.stringify(msg)}`).join(' · ');
    }
    return 'No se pudo guardar el registro.';
  }
}
