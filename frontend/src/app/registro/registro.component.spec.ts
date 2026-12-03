import { CicloRegistro, agrupar, comparar } from './registro.component';

const ciclo = (id: number, hibrido: number, rms: number | null, year = 2024): CicloRegistro => ({
  id, hibrido, year, terreno: 1, fecha_siembra: null, fecha_cosecha: null, condicion: 'Riego',
  hibrido_nombre: `H${hibrido}`, hibrido_marca: null, terreno_municipio: 'Arandas', terreno_estado: 'Jalisco',
  leche_ha: null, laboratorio_info: rms === null ? null : ({ rms } as CicloRegistro['laboratorio_info']),
});

describe('registro: orden y agrupación', () => {
  it('deja los vacíos al final en ambas direcciones', () => {
    expect([3, null, 1].sort((a, b) => comparar(a, b, 1))).toEqual([1, 3, null]);
    expect([3, null, 1].sort((a, b) => comparar(a, b, -1))).toEqual([3, 1, null]);
  });

  it('ordena grupos por el promedio de la columna numérica', () => {
    const filas = [ciclo(1, 1, 10), ciclo(2, 1, 20), ciclo(3, 2, 25), ciclo(4, 3, null)];
    const grupos = agrupar(filas, 'hibrido', 'rms', -1);
    expect(grupos.map(g => [g.etiqueta, g.filas.length, g.promedios.rms])).toEqual([
      ['H2', 1, 25], ['H1', 2, 15], ['H3', 1, null],
    ]);
  });

  it('ordena por la etiqueta del grupo cuando la columna es la del grupo', () => {
    const filas = [ciclo(1, 1, 10, 2019), ciclo(2, 1, 10, 2024), ciclo(3, 1, 10, 2021)];
    expect(agrupar(filas, 'year', 'year', -1).map(g => g.clave)).toEqual(['2024', '2021', '2019']);
  });
});
