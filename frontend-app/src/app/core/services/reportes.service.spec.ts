import { provideHttpClient } from '@angular/common/http';
import { provideHttpClientTesting, HttpTestingController } from '@angular/common/http/testing';
import { TestBed } from '@angular/core/testing';
import { environment } from '../../../environments/environment';
import { ReportesService } from './reportes.service';

describe('ReportesService', () => {
  let service: ReportesService;
  let httpTesting: HttpTestingController;

  beforeEach(() => {
    TestBed.configureTestingModule({
      providers: [provideHttpClient(), provideHttpClientTesting()],
    });
    service = TestBed.inject(ReportesService);
    httpTesting = TestBed.inject(HttpTestingController);
  });

  afterEach(() => httpTesting.verify());

  it('requests the report for the selected year and optional professional', () => {
    service.getCitasPorMedico(2026, 14).subscribe();

    const request = httpTesting.expectOne(
      `${environment.apiUrl}/reportes/citas/por-medico/?anio=2026&medico=14`,
    );
    expect(request.request.method).toBe('GET');
    request.flush({
      anio: 2026,
      meses: Array.from({ length: 12 }, (_, index) => index + 1),
      estados: [],
      profesionales: [],
      cantidad_total: 0,
      resultados: [],
    });
  });

  it('omits the professional filter when requesting all professionals', () => {
    service.getCitasPorMedico(2025).subscribe();

    const request = httpTesting.expectOne(
      `${environment.apiUrl}/reportes/citas/por-medico/?anio=2025`,
    );
    expect(request.request.method).toBe('GET');
    request.flush({
      anio: 2025,
      meses: Array.from({ length: 12 }, (_, index) => index + 1),
      estados: [],
      profesionales: [],
      cantidad_total: 0,
      resultados: [],
    });
  });
});
