import { Component, ChangeDetectionStrategy, OnInit, inject, signal, computed } from "@angular/core";
import { Router } from "@angular/router";
import { Header } from "../../../shared/components/header/Header";
import { Main } from "../main/Main";
import { Footer } from "../../../shared/components/footer/Footer";
import { MapView } from "../map-view/MapView";
import { ApiService } from "../../../services/api.service";
import { CommonModule } from "@angular/common";

export interface GroupedHibrido {
  hibrido_nombre: string;
  total_muestras: number;
  anos_estudiados: number[];
  ciclos_detalle: any[];
}

@Component({
  selector: "analytics",
  imports: [CommonModule, Header, Main, Footer, MapView],
  templateUrl: "./Analytics.html",
  changeDetection: ChangeDetectionStrategy.OnPush,
  host: { "[style.display]": "'contents'" },
})
export class Analytics implements OnInit {
  private apiService = inject(ApiService);

  labConfig: { [key: string]: { label: string, unit: string } } = {
    ms: { label: 'Materia seca (MS)', unit: '%' },
    pc: { label: 'Proteína cruda (PC)', unit: '%' },
    gc: { label: 'Grasa (GC)', unit: '%' },
    cen: { label: 'Cenizas (CEN)', unit: '%' },
    fdn: { label: 'Fibra detergente neutro (FDN)', unit: '%' },
    cnf: { label: 'Carbohidratos no fibrosos (CNF)', unit: '%' },
    pem: { label: 'Plantas emergidas (PEM)', unit: '%' },
    pff: { label: 'Floración femenina (PFF)', unit: '%' },
    dff: { label: 'Días a floración (DFF)', unit: ' días' },
    ucaff: { label: 'Unidades calor acumuladas (UCAFF)', unit: '' },
    npc: { label: 'Número de plantas cosechadas (NPC)', unit: '' },
    ppc: { label: 'Plantas cosechadas (PPC)', unit: '%' },
    rmf: { label: 'Rendimiento de materia fresca (RMF)', unit: ' t/ha' },
    rms: { label: 'Rendimiento de materia seca (RMS)', unit: ' t/ha' }
  };

  // Data Signals
  terrenos = signal<any[]>([]);
  ciclos = signal<any[]>([]);

  // Derived Filter Options
  estadoMunicipioOptions = computed(() => {
    // Create unique pairs of "Estado - Municipio" from ciclos data
    const map = new Map<string, number[]>();
    
    for (const ciclo of this.ciclos()) {
      if (ciclo.terreno_estado && ciclo.terreno_municipio) {
        const label = `${ciclo.terreno_estado} - ${ciclo.terreno_municipio}`;
        if (!map.has(label)) {
          map.set(label, []);
        }
        if (!map.get(label)!.includes(ciclo.terreno)) {
          map.get(label)!.push(ciclo.terreno);
        }
      }
    }

    return Array.from(map.entries()).map(([label, ids]) => ({
      label,
      terrenoIds: ids
    })).sort((a, b) => a.label.localeCompare(b.label));
  });

  aniosDisponibles = computed(() => {
    const years = new Set(this.ciclos().map(c => c.year).filter(y => y != null));
    return Array.from(years).sort((a, b) => b - a);
  });

  marcasDisponibles: string[] = [];
  condicionesDisponibles: string[] = [];

  // Dropdown UI States
  locationDropdownOpen = signal<boolean>(false);
  yearDropdownOpen = signal<boolean>(false);
  marcaDropdownOpen = signal<boolean>(false);
  condicionDropdownOpen = signal<boolean>(false);

  // State Signals (Multi-select)
  selectedLocation = signal<{ label: string, terrenoIds: number[] }[]>([]);
  selectedYear = signal<number[]>([]);
  selectedMarca = signal<string[]>([]);
  selectedCondicion = signal<string[]>([]);
  searchTerm = signal<string>('');

  // Expansion, Collapse and Selection map for Hierarchical Accordion
  collapsedMarcas = signal<Set<string>>(new Set());
  expandedHybrids = signal<Set<string>>(new Set());
  expandedRows = signal<Set<number>>(new Set());
  selectedCiclosIds = signal<Set<number>>(new Set());
  hibridoSortOption = signal<'alphabetical' | 'rms_desc'>('alphabetical');
  precioLeche = signal<number>(10.50);

  actualizarPrecioLeche(event: Event) {
    const inputElement = event.target as HTMLInputElement;
    const value = parseFloat(inputElement.value);
    if (!isNaN(value) && value > 0) {
      this.precioLeche.set(value);
    }
  }

  // MILK2024 se calcula solo en el backend (api/utils/milk_calculator.py)
  // null cuando el ciclo no tiene composición del forraje (proteína, ceniza y FDN)
  calcularLecheHa(ciclo: any): number | null {
    return ciclo.leche_ha ?? null;
  }

  // Computed Properties
  filteredCiclos = computed(() => {
    let c = this.ciclos();

    const marcas = this.selectedMarca();
    const locs = this.selectedLocation();
    const years = this.selectedYear();
    const conds = this.selectedCondicion();

    c = c.filter(ciclo => {
      let match = true;

      if (marcas.length > 0) {
        match = match && marcas.includes(ciclo.hibrido_marca);
      }

      if (locs.length > 0) {
        const isLocMatch = locs.some(l => l.terrenoIds.includes(ciclo.terreno));
        match = match && isLocMatch;
      }

      if (years.length > 0) {
        match = match && years.includes(ciclo.year);
      }

      if (conds.length > 0) {
        match = match && conds.includes(ciclo.condicion);
      }

      return match;
    });

    // Filter by Search Term (checking Marca, Híbrido, or Año)
    const term = this.searchTerm().toLowerCase().trim();
    if (term) {
      c = c.filter(ciclo => {
        const hName = ciclo.hibrido_nombre ? ciclo.hibrido_nombre.toLowerCase() : '';
        const hMarca = (ciclo.hibrido_marca && ciclo.hibrido_marca.trim() !== '') 
          ? ciclo.hibrido_marca.toLowerCase() 
          : 'sin marca registrada';
        const cYear = ciclo.year ? String(ciclo.year) : '';
        return hName.includes(term) || hMarca.includes(term) || cYear.includes(term);
      });
    }

    return c;
  });

  groupedHierarchy = computed(() => {
    const cycles = this.filteredCiclos() || [];
    const sortOpt = this.hibridoSortOption();
    
    const grouped = cycles.reduce((acc: any, ciclo: any) => {
      const marca = (ciclo.hibrido_marca && ciclo.hibrido_marca.trim() !== '') 
        ? ciclo.hibrido_marca 
        : 'Sin marca registrada';
      const hibrido = ciclo.hibrido_nombre || 'Desconocido';
      
      if (!acc[marca]) {
        acc[marca] = {};
      }
      if (!acc[marca][hibrido]) {
        acc[marca][hibrido] = [];
      }
      acc[marca][hibrido].push(ciclo);
      return acc;
    }, {});
    
    const result = Object.keys(grouped).map(marcaName => {
      const hibridosMap = grouped[marcaName];
      const hibridos = Object.keys(hibridosMap).map(hibridoName => {
        const cyclesList = hibridosMap[hibridoName];
        
        // Calculate average RMS for this hybrid to allow sorting by RMS
        const validRmsValues = cyclesList.map((c: any) => c.laboratorio_info?.rms).filter((v: any) => typeof v === 'number');
        const avgRms = validRmsValues.length > 0 
          ? validRmsValues.reduce((sum: number, val: number) => sum + val, 0) / validRmsValues.length 
          : 0;

        return {
          hibrido_nombre: hibridoName,
          avg_rms: avgRms,
          ciclos: cyclesList.sort((a: any, b: any) => b.year - a.year)
        };
      });

      // Sort hybrids within brand based on selector option
      if (sortOpt === 'rms_desc') {
        hibridos.sort((a: any, b: any) => b.avg_rms - a.avg_rms);
      } else {
        hibridos.sort((a: any, b: any) => a.hibrido_nombre.localeCompare(b.hibrido_nombre));
      }
      
      return {
        marca: marcaName,
        hibridos: hibridos
      };
    }).sort((a: any, b: any) => a.marca.localeCompare(b.marca));
    
    return result;
  });

  groupedHibridos = computed<GroupedHibrido[]>(() => {
    const filtered = this.filteredCiclos();
    const groupsMap = new Map<string, any[]>();

    filtered.forEach(ciclo => {
      const name = ciclo.hibrido_nombre || 'Desconocido';
      if (!groupsMap.has(name)) {
        groupsMap.set(name, []);
      }
      groupsMap.get(name)!.push(ciclo);
    });

    const result: GroupedHibrido[] = Array.from(groupsMap.entries()).map(([name, detail]) => {
      const uniqueYears = Array.from(new Set(detail.map(d => d.year))).sort((a, b) => b - a);
      return {
        hibrido_nombre: name,
        total_muestras: detail.length,
        anos_estudiados: uniqueYears,
        ciclos_detalle: detail
      };
    });

    result.sort((a, b) => a.hibrido_nombre.localeCompare(b.hibrido_nombre));

    return result;
  });

  selectedCiclosObjects = computed(() => {
    const all = this.ciclos();
    const selectedIds = this.selectedCiclosIds();
    return all.filter(c => selectedIds.has(c.id));
  });

  constructor(private router: Router) { }

  ngOnInit() {
    this.apiService.getTerrenos().subscribe({
      next: (data) => {
        console.log('Terrenos:', data);
        this.terrenos.set(data);
      },
      error: (error) => console.error('Error al obtener Terrenos:', error)
    });

    this.apiService.getCiclos().subscribe({
      next: (data) => {
        console.log('Ciclos:', data);
        const ciclosArray = data.results ? data.results : (Array.isArray(data) ? data : [data]);
        this.ciclos.set(ciclosArray);
        this.marcasDisponibles = Array.from(new Set(ciclosArray.map((c: any) => c.hibrido_marca).filter((m: any) => m))).sort((a: any, b: any) => a.localeCompare(b)) as string[];
        this.condicionesDisponibles = Array.from(new Set(ciclosArray.map((c: any) => c.condicion).filter((c: any) => c))).sort((a: any, b: any) => a.localeCompare(b)) as string[];
      },
      error: (error) => console.error('Error al obtener Ciclos:', error)
    });
  }

  // Interaction Methods
  toggleDropdown(dropdown: 'location' | 'year' | 'marca' | 'condicion') {
    if (dropdown === 'location') this.locationDropdownOpen.update(v => !v);
    if (dropdown === 'year') this.yearDropdownOpen.update(v => !v);
    if (dropdown === 'marca') this.marcaDropdownOpen.update(v => !v);
    if (dropdown === 'condicion') this.condicionDropdownOpen.update(v => !v);
  }

  toggleLocationSelection(option: { label: string, terrenoIds: number[] }) {
    const current = this.selectedLocation();
    const exists = current.find(l => l.label === option.label);
    if (exists) {
      this.selectedLocation.set(current.filter(l => l.label !== option.label));
    } else {
      this.selectedLocation.set([...current, option]);
    }
  }

  toggleYearSelection(year: number) {
    const current = this.selectedYear();
    if (current.includes(year)) {
      this.selectedYear.set(current.filter(y => y !== year));
    } else {
      this.selectedYear.set([...current, year]);
    }
  }

  toggleMarcaSelection(marca: string) {
    const current = this.selectedMarca();
    if (current.includes(marca)) {
      this.selectedMarca.set(current.filter(m => m !== marca));
    } else {
      this.selectedMarca.set([...current, marca]);
    }
  }

  toggleCondicionSelection(cond: string) {
    const current = this.selectedCondicion();
    if (current.includes(cond)) {
      this.selectedCondicion.set(current.filter(c => c !== cond));
    } else {
      this.selectedCondicion.set([...current, cond]);
    }
  }

  isLocSelected(label: string): boolean {
    return this.selectedLocation().some(l => l.label === label);
  }

  isYearSelected(year: number): boolean {
    return this.selectedYear().includes(year);
  }

  isMarcaSelected(marca: string): boolean {
    return this.selectedMarca().includes(marca);
  }

  isCondicionSelected(cond: string): boolean {
    return this.selectedCondicion().includes(cond);
  }

  limpiarFiltros() {
    this.selectedLocation.set([]);
    this.selectedYear.set([]);
    this.selectedMarca.set([]);
    this.selectedCondicion.set([]);
    this.searchTerm.set('');
  }

  onSearch(event: Event) {
    const inputElement = event.target as HTMLInputElement;
    this.searchTerm.set(inputElement.value);
  }

  limpiarBusqueda() {
    this.searchTerm.set('');
  }

  getValidLabMetrics(labInfo: any) {
    if (!labInfo) return [];
    const excludedKeys = ['id', 'ciclo', 'metodologia'];
    return Object.keys(labInfo)
      .filter(key => !excludedKeys.includes(key) && labInfo[key] !== null && labInfo[key] !== undefined && labInfo[key] !== '')
      .map(key => {
        const config = this.labConfig[key] || { label: key.toUpperCase(), unit: '' };
        return {
          key,
          label: config.label,
          unit: config.unit,
          value: labInfo[key]
        };
      });
  }

  limpiarSelecciones() {
    this.selectedCiclosIds.set(new Set<number>());
  }

  enfocarEnTabla(hibrido_nombre: string) {
    const cycle = this.filteredCiclos().find((c: any) => c.hibrido_nombre === hibrido_nombre);
    if (!cycle) return;
    const marca = (cycle.hibrido_marca && cycle.hibrido_marca.trim() !== '') ? cycle.hibrido_marca : 'Sin marca registrada';

    // Expand Marca by removing from collapsedMarcas
    const collapsedM = new Set(this.collapsedMarcas());
    if (collapsedM.has(marca)) {
      collapsedM.delete(marca);
      this.collapsedMarcas.set(collapsedM);
    }

    // Expand Hybrid by adding to expandedHybrids
    const key = `${marca}::${hibrido_nombre}`;
    const expandedH = new Set(this.expandedHybrids());
    expandedH.add(key);
    this.expandedHybrids.set(expandedH);

    // Select the cycles of this hybrid
    this.toggleHibridoSelection(marca, hibrido_nombre);
  }

  hibridosSeleccionados = computed(() => {
    const selectedIds = this.selectedCiclosIds();
    if (selectedIds.size === 0) return [];

    const hybMap = new Map<string, any>();

    // Group all globally matched cycles that are specifically selected
    this.groupedHibridos().forEach(h => {
      const selectedCyclesOfHybrid = h.ciclos_detalle.filter((c: any) => selectedIds.has(c.id));
      if (selectedCyclesOfHybrid.length > 0) {
        hybMap.set(h.hibrido_nombre, { ...h, selected_ciclos: selectedCyclesOfHybrid });
      }
    });

    const result: any[] = [];
    hybMap.forEach((hyb, nombre) => {
      const statsAccumulator: any = {};
      const metrics = Object.keys(this.labConfig);

      hyb.selected_ciclos.forEach((c: any) => {
        const lab = c.laboratorio_info;
        if (lab) {
          metrics.forEach(m => {
            if (typeof lab[m] === 'number') {
              if (!statsAccumulator[m]) statsAccumulator[m] = { sum: 0, count: 0 };
              statsAccumulator[m].sum += lab[m];
              statsAccumulator[m].count++;
            }
          });
        }
      });

      const promedio: any = {};
      metrics.forEach(m => {
        const s = statsAccumulator[m];
        promedio[m] = s && s.count > 0 ? (s.sum / s.count).toFixed(2) : '--';
      });

      result.push({ ...hyb, promedio });
    });


    return result;
  });

  toggleSeleccion(hibridoInput: any) {
    if (typeof hibridoInput === 'number') {
      this.toggleRowSelection(hibridoInput);
      return;
    }

    const nombre = hibridoInput.hibrido_nombre || hibridoInput.hibrido || hibridoInput;
    if (typeof nombre === 'string') {
      const cycle = this.filteredCiclos().find((c: any) => c.hibrido_nombre === nombre);
      if (cycle) {
        const marca = (cycle.hibrido_marca && cycle.hibrido_marca.trim() !== '') ? cycle.hibrido_marca : 'Sin marca registrada';
        this.toggleHibridoSelection(marca, nombre);
      }
    }
  }

  toggleHibridoSelection(marca: string, hibrido_nombre: string) {
    const brand = this.groupedHierarchy().find(b => b.marca === marca);
    if (!brand) return;
    const h = brand.hibridos.find((x: any) => x.hibrido_nombre === hibrido_nombre);
    if (!h) return;
    const current = new Set(this.selectedCiclosIds());
    const isSelected = h.ciclos.every((c: any) => current.has(c.id));
    h.ciclos.forEach((c: any) => {
      if (isSelected) {
        current.delete(c.id);
      } else {
        current.add(c.id);
      }
    });
    this.selectedCiclosIds.set(current);
  }

  isHybridSelected(marca: string, hibrido_nombre: string): boolean {
    const brand = this.groupedHierarchy().find(b => b.marca === marca);
    if (!brand) return false;
    const h = brand.hibridos.find((x: any) => x.hibrido_nombre === hibrido_nombre);
    if (!h || h.ciclos.length === 0) return false;
    return h.ciclos.every((c: any) => this.selectedCiclosIds().has(c.id));
  }

  // Promedio solo de los ciclos con análisis; null si ninguno lo tiene
  calcularHibridoLecheHa(hibrido: any): number | null {
    const valores: number[] = (hibrido?.ciclos ?? []).map((c: any) => this.calcularLecheHa(c)).filter((v: number | null) => v !== null);
    return valores.length ? valores.reduce((a, b) => a + b, 0) / valores.length : null;
  }

  toggleRowSelection(id: number) {
    const selected = new Set(this.selectedCiclosIds());
    if (selected.has(id)) {
      selected.delete(id);
    } else {
      selected.add(id);
    }
    this.selectedCiclosIds.set(selected);
  }

  toggleRowExpansion(id: number, event: Event) {
    const target = event.target as HTMLElement;
    if (target.tagName.toLowerCase() === 'input' && target.getAttribute('type') === 'checkbox') {
      return;
    }

    const expanded = new Set(this.expandedRows());
    if (expanded.has(id)) {
      expanded.delete(id);
    } else {
      expanded.add(id);
    }
    this.expandedRows.set(expanded);
  }

  toggleMarcaExpansion(marca: string) {
    const collapsed = new Set(this.collapsedMarcas());
    if (collapsed.has(marca)) {
      collapsed.delete(marca);
    } else {
      collapsed.add(marca);
    }
    this.collapsedMarcas.set(collapsed);
  }

  toggleHierarchyHybridExpansion(marca: string, hibrido: string) {
    const key = `${marca}::${hibrido}`;
    const expanded = new Set(this.expandedHybrids());
    if (expanded.has(key)) {
      expanded.delete(key);
    } else {
      expanded.add(key);
    }
    this.expandedHybrids.set(expanded);
  }

  isMarcaExpanded(marca: string): boolean {
    return !this.collapsedMarcas().has(marca);
  }

  isHierarchyHybridExpanded(marca: string, hibrido: string): boolean {
    return this.expandedHybrids().has(`${marca}::${hibrido}`);
  }

  toggleAllExpansionState() {
    const allExpanded = this.collapsedMarcas().size === 0;
    if (allExpanded) {
      const brandNames = new Set<string>();
      this.groupedHierarchy().forEach(brandGroup => {
        brandNames.add(brandGroup.marca);
      });
      this.collapsedMarcas.set(brandNames);
    } else {
      this.collapsedMarcas.set(new Set<string>());
    }
  }

  get areAllHierarchyNodesExpanded(): boolean {
    return this.collapsedMarcas().size === 0;
  }

  toggleMarcaSelectionInHierarchy(hibridos: any[], event: Event) {
    const isChecked = (event.target as HTMLInputElement).checked;
    const currentSelected = new Set(this.selectedCiclosIds());
    
    hibridos.forEach(h => {
      h.ciclos.forEach((c: any) => {
        if (isChecked) {
          currentSelected.add(c.id);
        } else {
          currentSelected.delete(c.id);
        }
      });
    });
    
    this.selectedCiclosIds.set(currentSelected);
  }

  isMarcaSelectedInHierarchy(hibridos: any[]): boolean {
    if (hibridos.length === 0) return false;
    return hibridos.every(h => h.ciclos.every((c: any) => this.selectedCiclosIds().has(c.id)));
  }

  toggleHybridSelectionInHierarchy(hibridoCiclos: any[], event: Event) {
    const isChecked = (event.target as HTMLInputElement).checked;
    const currentSelected = new Set(this.selectedCiclosIds());
    
    hibridoCiclos.forEach(c => {
      if (isChecked) {
        currentSelected.add(c.id);
      } else {
        currentSelected.delete(c.id);
      }
    });
    
    this.selectedCiclosIds.set(currentSelected);
  }

  isHybridSelectedInHierarchy(hibridoCiclos: any[]): boolean {
    if (hibridoCiclos.length === 0) return false;
    return hibridoCiclos.every(c => this.selectedCiclosIds().has(c.id));
  }

  toggleAllSelection(event: Event) {
    const isChecked = (event.target as HTMLInputElement).checked;
    const currentSelected = new Set(this.selectedCiclosIds());

    this.filteredCiclos().forEach(c => {
      if (isChecked) {
        currentSelected.add(c.id);
      } else {
        currentSelected.delete(c.id);
      }
    });

    this.selectedCiclosIds.set(currentSelected);
  }

  isRowExpanded(id: number): boolean {
    return this.expandedRows().has(id);
  }

  isRowSelected(id: number): boolean {
    return this.selectedCiclosIds().has(id);
  }

  get isAllFilteredSelected(): boolean {
    const filtered = this.filteredCiclos();
    if (filtered.length === 0) return false;
    return filtered.every(c => this.selectedCiclosIds().has(c.id));
  }
}
