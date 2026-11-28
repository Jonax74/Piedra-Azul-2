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

  const buildReport = (
    anio: number,
    cantidadTotal = 3,
  ): ReporteCitasPorMedico => ({
    anio,
    meses: Array.from({ length: 12 }, (_, index) => index + 1),
    estados: [],
    profesionales: [
      { medico_id: 8, medico: 'Ana Gómez', tipo_profesional: 'MEDICO' },
      { medico_id: 9, medico: 'Luis Pérez', tipo_profesional: 'TERAPISTA' },
    ],
    cantidad_total: cantidadTotal,
    resultados: [],
  });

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

  it('does not show the professional filter to doctors', async () => {
    roles = ['MEDICO'];
    getReport.mockClear();
    fixture.destroy();
    await createFixture();

    const element = fixture.nativeElement as HTMLElement;
    expect(element.querySelector('#report-professional')).toBeNull();
    expect(getReport).toHaveBeenCalledWith(component.currentYear, undefined);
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
