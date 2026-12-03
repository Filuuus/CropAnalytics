import { Pipe, PipeTransform } from '@angular/core';

/** {marca, nombre} → 'MARCA – nombre'; sin marca, solo el nombre (antes salía '- CRM77'). */
@Pipe({ name: 'nombreHibrido' })
export class NombreHibridoPipe implements PipeTransform {
  transform(h: { marca?: string | null; nombre: string } | null | undefined): string {
    if (!h) return '';
    return h.marca?.trim() ? `${h.marca.trim()} – ${h.nombre}` : h.nombre;
  }
}
