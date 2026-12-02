import { HttpErrorResponse } from '@angular/common/http';
import { ComponentFixture, TestBed } from '@angular/core/testing';
import { NEVER, Subject, of, throwError } from 'rxjs';
import { Auth } from '../../core/services/auth';
import { ReportesService } from '../../core/services/reportes.service';
import { ReporteCitasPorMedico } from '../../shared/models/reporte-citas.model';
import { ReporteCitas } from './reporte-citas';

describe('ReporteCitas', () => {
  let fixture: ComponentFixture<ReporteCitas>;
  let component: ReporteCitas;
  let roles: string[];
  let getReport: ReturnType<typeof vi.fn>;

  const states: ReporteCitasPorMedico['estados'] = [
    { codigo: 'PROGRAMADA', nombre: 'Programada' },
    { codigo: 'CONFIRMADA', nombre: 'Confirmada' },
    { codigo: 'CANCELADA', nombre: 'Cancelada' },
    { codigo: 'REAGENDADA', nombre: 'Reagendada' },
    { codigo: 'ATENDIDA', nombre: 'Atendida' },
    { codigo: 'NO_ASISTIDA', nombre: 'No asistida' },
  ];

  const buildReport = (
    anio: number,
    cantidadTotal = 3,
  ): ReporteCitasPorMedico => {
    const meses = Array.from({ length: 12 }, (_, index) => index + 1);
    const profesionales: ReporteCitasPorMedico['profesionales'] = [
      { medico_id: 8, medico: 'Ana Gómez', tipo_profesional: 'MEDICO' },
      { medico_id: 9, medico: 'Luis Pérez', tipo_profesional: 'TERAPISTA' },
    ];

    return {
      anio,
      meses,
      estados: states,
      profesionales,
      cantidad_total: cantidadTotal,
      resultados: profesionales.flatMap((professional) =>
        meses.flatMap((mes) => states.map((state) => ({
          anio,
          mes,
          medico_id: professional.medico_id,
          medico: professional.medico,
          tipo_profesional: professional.tipo_profesional,
          estado: state.codigo,
          cantidad: professional.medico_id !== 8 || mes !== 1
            ? 0
            : state.codigo === 'PROGRAMADA'
              ? Math.max(0, cantidadTotal - 1)
              : state.codigo === 'ATENDIDA' && cantidadTotal > 0
                ? 1
                : 0,
        }))),
      ),
    };
  };

  const createFixture = async (): Promise<void> => {
    fixture = TestBed.createComponent(ReporteCitas);
    component = fixture.componentInstance;
    fixture.detectChanges();
    await fixture.whenStable();
  };

  beforeEach(async () => {
    roles = ['AGENDADOR'];
    getReport = vi.fn((anio: number) => of(buildReport(anio)));
    await TestBed.configureTestingModule({
      imports: [ReporteCitas],
      providers: [
        { provide: Auth, useValue: { roles: () => roles } },
        { provide: ReportesService, useValue: { getCitasPorMedico: getReport } },
      ],
    }).compileComponents();
    await createFixture();
  });

  it('loads the annual report and exposes searchable professional filters to schedulers', () => {
    const element = fixture.nativeElement as HTMLElement;

    expect(getReport).toHaveBeenCalledWith(component.currentYear, undefined);
    expect(element.querySelector('#report-professional')).not.toBeNull();
    expect(component.professionalOptions[0]).toEqual({
      value: '',
      label: 'Todos los profesionales',
    });
    expect(element.textContent).toContain('3');
  });

  it('renders an accessible monthly chart and per-state table with all months', () => {
    const element = fixture.nativeElement as HTMLElement;
    const chart = element.querySelector('app-monthly-appointments-chart svg');
    const table = element.querySelector('app-report-details-table table');
    const rows = table?.querySelectorAll('tbody tr');
    const headers = Array.from(table?.querySelectorAll('thead th') ?? [])
      .map((header) => header.textContent?.trim());

    expect(chart?.getAttribute('role')).toBe('img');
    expect(chart?.getAttribute('aria-labelledby')).toBe(
      'monthly-chart-title monthly-chart-description',
    );
    expect(chart?.textContent).toContain('Ene');
    expect(
      Array.from(chart?.querySelectorAll('rect title') ?? [])
        .map((title) => title.textContent?.trim()),
    ).toContain('Ana Gómez · enero: 3 citas');
    expect(element.textContent).toContain('Citas por mes, profesional y estado');
    expect(rows).toHaveLength(24);
    expect(headers).toEqual([
      'Mes', 'Profesional', 'Programada', 'Confirmada',
      'Cancelada', 'Reagendada', 'Atendida', 'No asistida', 'Total',
    ]);
    expect(rows?.[0].querySelectorAll('td')[1].textContent?.trim()).toBe('2');
    expect(rows?.[0].querySelectorAll('td')[5].textContent?.trim()).toBe('1');
    expect(table?.querySelector('tfoot')?.textContent).toContain('Total general');
  });

  it('does not show the professional filter to doctors', async () => {
    roles = ['MEDICO'];
    getReport.mockClear();
    fixture.destroy();
    await createFixture();

    const element = fixture.nativeElement as HTMLElement;
    expect(element.querySelector('#report-professional')).toBeNull();
    expect(getReport).toHaveBeenCalledWith(component.currentYear, undefined);
  });

  it('lets auditors filter the read-only report by professional', async () => {
    roles = ['AUDITOR'];
    getReport.mockClear();
    fixture.destroy();
    await createFixture();

    expect(fixture.nativeElement.querySelector('#report-professional')).not.toBeNull();
    expect(getReport).toHaveBeenCalledWith(component.currentYear, undefined);

    component.onProfessionalChange('9');

    expect(getReport).toHaveBeenLastCalledWith(component.currentYear, 9);
  });

  it('requests again when changing year or selecting a professional', () => {
    component.onYearChange(component.currentYear - 1);
    component.onProfessionalChange('9');

    expect(getReport).toHaveBeenNthCalledWith(2, component.currentYear - 1, undefined);
    expect(getReport).toHaveBeenNthCalledWith(3, component.currentYear - 1, 9);
  });

  it('rejects future years without making another request', () => {
    getReport.mockClear();
    component.onYearChange(component.currentYear + 1);
    fixture.detectChanges();

    expect(getReport).not.toHaveBeenCalled();
    expect(fixture.nativeElement.textContent).toContain(
      'El año debe ser el actual o uno anterior.',
    );
  });

  it('shows an empty state when the selected report has no appointments', () => {
    getReport.mockImplementation((anio: number) => of(buildReport(anio, 0)));
    component.onYearChange(component.currentYear - 1);
    fixture.detectChanges();

    expect(fixture.nativeElement.textContent).toContain(
      'No hay citas registradas para este año/filtro',
    );
  });

  it('shows a loading state while the report request is pending', () => {
    getReport.mockReturnValue(NEVER);
    component.onYearChange(component.currentYear - 1);
    fixture.detectChanges();

    expect(fixture.nativeElement.querySelector('[role="status"]')?.textContent)
      .toContain('Cargando datos del reporte');
  });

  it('surfaces the API error message', () => {
    getReport.mockReturnValue(throwError(() => new HttpErrorResponse({
      status: 500,
      error: { detail: 'No se pudo consultar el reporte.' },
    })));
    component.onYearChange(component.currentYear - 1);
    fixture.detectChanges();

    expect(fixture.nativeElement.textContent).toContain(
      'No se pudo consultar el reporte.',
    );
  });

  it('ignores a report response that arrives after a newer filter request', () => {
    const staleResponse = new Subject<ReporteCitasPorMedico>();
    const currentResponse = new Subject<ReporteCitasPorMedico>();
    getReport
      .mockReturnValueOnce(staleResponse)
      .mockReturnValueOnce(currentResponse);

    component.onYearChange(component.currentYear - 1);
    component.onYearChange(component.currentYear);
    currentResponse.next(buildReport(component.currentYear, 6));
    staleResponse.next(buildReport(component.currentYear - 1, 2));
    fixture.detectChanges();

    expect(component.report?.anio).toBe(component.currentYear);
    expect(component.report?.cantidad_total).toBe(6);
  });
});
