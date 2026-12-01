import { NgZone } from '@angular/core';
import { ComponentFixture, TestBed } from '@angular/core/testing';
import { ActivatedRoute, provideRouter } from '@angular/router';
import { of, Subject, throwError } from 'rxjs';
import { Auth } from '../../core/services/auth';
import { CitasService } from '../../core/services/citas.service';
import { MedicosService } from '../../core/services/medicos.service';
import { PersonasService } from '../../core/services/personas.service';
import { Agenda } from './agenda';
import { Cita } from '../../shared/models/cita.model';

describe('Agenda', () => {
  let component: Agenda;
  let fixture: ComponentFixture<Agenda>;
  let citasService: { getAgenda: ReturnType<typeof vi.fn> };
  let getAgendaMedico: ReturnType<typeof vi.fn>;
  let getAgenda: ReturnType<typeof vi.fn>;
  let getFechasAgenda: ReturnType<typeof vi.fn>;
  let exportarAgenda: ReturnType<typeof vi.fn>;
  let exportarAgendaMedico: ReturnType<typeof vi.fn>;
  let getHistorialPaciente: ReturnType<typeof vi.fn>;
  let getMedicos: ReturnType<typeof vi.fn>;
  let getPersonas: ReturnType<typeof vi.fn>;
  let getPacientes: ReturnType<typeof vi.fn>;
  let roles: string[];
  let routeData: { seccion: 'agenda' | 'historial' };
  let agendaResponse: Subject<{
    cantidad: number;
    resultados: Array<{
      paciente: number;
      medico: number;
      fecha_hora: string;
      estado: string;
      medico_detalle?: {
        persona?: {
          primer_nombre?: string;
          primer_apellido?: string;
        };
      };
    }>;
  }>;

  beforeEach(async () => {
    routeData = { seccion: 'agenda' };
    agendaResponse = new Subject();
    getAgendaMedico = vi.fn(() => agendaResponse.asObservable());
    getFechasAgenda = vi.fn((requestedMonth: string) => of({
      mes: requestedMonth,
      fechas: [`${requestedMonth}-12`],
    }));
    getAgenda = vi.fn(() => of({ cantidad: 0, resultados: [] }));
    exportarAgenda = vi.fn(() => of(new Blob(['Fecha,Hora'])));
    exportarAgendaMedico = vi.fn(() => of(new Blob(['Fecha;Hora'])));
    getHistorialPaciente = vi.fn(() => of({
      paciente: {
        nombre: 'Ana Paciente',
        cedula: 10000001,
        fecha_nacimiento: '1992-01-01',
        genero: 'Mujer',
        telefono: '3000000000',
        correo: null,
      },
      cantidad: 1,
      citas: [{
        id: 1,
        fecha_hora: '2099-01-05T10:00:00-05:00',
        medico: 'Carlos Medico',
        tipo_profesional: 'MEDICO',
        estado: 'Programada',
      }],
    }));
    getMedicos = vi.fn(() => of([]));
    getPersonas = vi.fn(() => of([]));
    getPacientes = vi.fn(() => of([{
      persona: {
        id: 1,
        dni: 10000001,
        primer_nombre: 'Ana',
        primer_apellido: 'Paciente',
      },
    }]));
    roles = ['MEDICO'];
    citasService = { getAgenda };
    await TestBed.configureTestingModule({
      imports: [Agenda],
      providers: [
        provideRouter([]),
        { provide: ActivatedRoute, useValue: { snapshot: { data: routeData } } },
        { provide: Auth, useValue: { roles: () => roles, hasAnyRole: (allowed: string[]) => roles.some((role) => allowed.includes(role)) } },
        {
          provide: CitasService,
          useValue: {
            getAgendaMedico,
            getAgenda,
            getFechasAgenda,
            exportarAgenda,
            exportarAgendaMedico,
            getHistorialPaciente,
          },
        },
        { provide: MedicosService, useValue: { getMedicos } },
        { provide: PersonasService, useValue: { getPersonas, getPacientes } },
      ],
    }).compileComponents();

    fixture = TestBed.createComponent(Agenda);
    component = fixture.componentInstance;
    fixture.detectChanges();
    await fixture.whenStable();
  });

  it('requests the selected doctor/date filters and resets pagination', () => {
    roles = ['ADMIN'];
    fixture.destroy();
    fixture = TestBed.createComponent(Agenda);
    component = fixture.componentInstance;
    fixture.detectChanges();

    const appointment = { id: 3, paciente: 10, medico: 8, estado: 'PROGRAMADA' } as Cita;
    citasService.getAgenda.mockReturnValue(
      of({ cantidad: 1, resultados: [appointment] }),
    );
    component.currentPage = 4;
    component.selectedProfessional = '8';
    component.selectedDate = '2099-01-05';

    component.search();

    expect(citasService.getAgenda).toHaveBeenCalledWith(8, '2099-01-05', 'agenda');
    expect(component.appointments()).toEqual([appointment]);
    expect(component.currentPage).toBe(1);
    expect(component.feedback()).toContain('Se encontraron 1 citas');
  });

  it('requests admin calendar dates for the history route', async () => {
    const month = `${component.calendarMonth.getFullYear()}-${String(component.calendarMonth.getMonth() + 1).padStart(2, '0')}`;
    roles = ['ADMIN'];
    routeData.seccion = 'historial';
    fixture.destroy();
    fixture = TestBed.createComponent(Agenda);
    component = fixture.componentInstance;
    fixture.detectChanges();
    await fixture.whenStable();

    expect(component.seccion()).toBe('historial');
    expect(getFechasAgenda).toHaveBeenLastCalledWith(month, undefined, 'historial');
  });

  it('lets auditors filter the read-only agenda by professional and date', async () => {
    const month = `${component.calendarMonth.getFullYear()}-${String(component.calendarMonth.getMonth() + 1).padStart(2, '0')}`;
    roles = ['AUDITOR'];
    getMedicos.mockReturnValue(of([{
      persona: 12,
      estado: 'ACTIVO',
      tipo_profesional: 'MEDICO',
    }]));
    getPersonas.mockReturnValue(of([{
      id: 12,
      dni: 90000012,
      primer_nombre: 'Carlos',
      primer_apellido: 'Mora',
    }]));
    fixture.destroy();
    fixture = TestBed.createComponent(Agenda);
    component = fixture.componentInstance;
    fixture.detectChanges();
    await fixture.whenStable();

    expect(component.isAuditor).toBe(true);
    expect(getFechasAgenda).toHaveBeenLastCalledWith(month, undefined, 'agenda');

    component.selectedProfessional = '12';
    component.onProfessionalChange();

    expect(getFechasAgenda).toHaveBeenLastCalledWith(month, 12, 'agenda');
    expect(getAgenda).toHaveBeenLastCalledWith(12, undefined, 'agenda');
  });

  it('paginates appointments without moving beyond either end', () => {
    component.appointments.set(Array.from(
      { length: 21 },
      (_, index) => ({ id: index + 1 }) as Cita,
    ));

    expect(component.totalPages).toBe(3);
    expect(component.paginatedAppointments).toHaveLength(10);
    component.previousPage();
    expect(component.currentPage).toBe(1);
    component.nextPage();
    component.nextPage();
    component.nextPage();
    expect(component.currentPage).toBe(3);
    expect(component.paginatedAppointments).toHaveLength(1);
  });

  it('uses appointment identifiers when patient details are absent', () => {
    const appointment = { paciente: 10 } as Cita;

    expect(component.patientName(appointment)).toBe('Paciente #10');
  });

  it('renders the initial agenda as soon as the request completes', async () => {
    const month = `${component.calendarMonth.getFullYear()}-${String(component.calendarMonth.getMonth() + 1).padStart(2, '0')}`;
    expect(fixture.nativeElement.textContent).toContain('Cargando tus citas');

    agendaResponse.next({
      cantidad: 1,
      resultados: [{
        paciente: 1,
        medico: 1,
        fecha_hora: `${month}-12T08:00:00-05:00`,
        estado: 'PROGRAMADA',
      }],
    });
    await fixture.whenStable();

    expect(fixture.nativeElement.querySelectorAll('.appointment-row')).toHaveLength(1);
    expect(fixture.nativeElement.textContent).toContain('Se encontraron 1 citas');
  });

  it('renders NO_ASISTIDA as NO ASISTIDA in the staff history table', async () => {
    roles = ['AGENDADOR'];
    routeData.seccion = 'historial';
    getAgenda.mockReturnValue(of({
      cantidad: 1,
      resultados: [{
        id: 1,
        paciente: 1,
        medico: 1,
        fecha_hora: '2026-10-12T08:00:00-05:00',
        estado: 'NO_ASISTIDA',
      }],
    }));
    fixture.destroy();
    fixture = TestBed.createComponent(Agenda);
    component = fixture.componentInstance;
    fixture.detectChanges();
    await fixture.whenStable();

    const status = fixture.nativeElement.querySelector(
      '.appointment-row .status-pill',
    ) as HTMLElement;
    expect(status.textContent.trim()).toBe('NO ASISTIDA');
    expect(status.textContent).not.toContain('NO_ASISTIDA');
  });

  it('renders the initial agenda when the request completes outside Angular', async () => {
    const month = `${component.calendarMonth.getFullYear()}-${String(component.calendarMonth.getMonth() + 1).padStart(2, '0')}`;

    TestBed.inject(NgZone).runOutsideAngular(() => {
      agendaResponse.next({
        cantidad: 1,
        resultados: [{
          paciente: 1,
          medico: 1,
          fecha_hora: `${month}-12T08:00:00-05:00`,
          estado: 'PROGRAMADA',
        }],
      });
    });
    await fixture.whenStable();

    expect(fixture.nativeElement.querySelectorAll('.appointment-row')).toHaveLength(1);
    expect(fixture.nativeElement.textContent).toContain('Se encontraron 1 citas');
  });

  it('shows doctors only their own agenda and enables only days with appointments', () => {
    const now = new Date();
    const month = `${now.getFullYear()}-${String(now.getMonth() + 1).padStart(2, '0')}`;
    agendaResponse.next({
      cantidad: 3,
      resultados: [
        {
          paciente: 1,
          medico: 1,
          fecha_hora: `${month}-12T08:00:00-05:00`,
          estado: 'PROGRAMADA',
          medico_detalle: {
            persona: { primer_nombre: 'Valentina', primer_apellido: 'Pabon' },
          },
        },
        {
          paciente: 2,
          medico: 1,
          fecha_hora: `${month}-14T08:00:00-05:00`,
          estado: 'CONFIRMADA',
        },
        {
          paciente: 3,
          medico: 1,
          fecha_hora: `${month}-15T08:00:00-05:00`,
          estado: 'CANCELADA',
        },
      ],
    });
    fixture.detectChanges();

    expect(component.isDoctorOnly).toBe(true);
    expect(getAgendaMedico).toHaveBeenCalledWith(undefined, 'agenda');
    expect(getMedicos).not.toHaveBeenCalled();
    expect(getPersonas).not.toHaveBeenCalled();
    expect(fixture.nativeElement.querySelector('select')).toBeNull();
    expect(fixture.nativeElement.querySelector('input[type="date"]')).toBeNull();
    const availableDate = `${month}-12`;
    const unavailableDate = `${month}-13`;
    const cancelledDate = `${month}-15`;
    expect(component.availableAppointmentDates().has(availableDate)).toBe(true);
    expect(component.availableAppointmentDates().has(cancelledDate)).toBe(false);
    fixture.nativeElement.querySelector('.calendar-trigger').click();
    fixture.detectChanges();
    expect(fixture.nativeElement.querySelector('.calendar-popup')).not.toBeNull();
    expect(component.calendarCells().find((day) => day?.iso === availableDate)?.hasAppointments).toBe(true);
    expect(component.calendarCells().find((day) => day?.iso === unavailableDate)?.hasAppointments).toBe(false);
    expect(fixture.nativeElement.querySelector('.calendar-day.available-day')).not.toBeNull();

    const unavailableDay = fixture.nativeElement.querySelector(
      `.calendar-day[aria-label="${unavailableDate}, sin citas"]`,
    ) as HTMLButtonElement;
    expect(unavailableDay.disabled).toBe(true);

    const availableDay = fixture.nativeElement.querySelector(
      `.calendar-day[aria-label="${availableDate}, tiene citas"]`,
    ) as HTMLButtonElement;
    const callsBeforeSelection = getAgendaMedico.mock.calls.length;
    availableDay.click();
    fixture.detectChanges();

    expect(component.selectedDate).toBe(availableDate);
    expect(component.isCalendarOpen).toBe(false);
    expect(component.appointments()).toHaveLength(1);
    expect(component.appointments()[0].fecha_hora.startsWith(availableDate)).toBe(true);
    expect(getAgendaMedico).toHaveBeenCalledTimes(callsBeforeSelection);
    expect(fixture.nativeElement.querySelector('.export-button')).not.toBeNull();
    expect(fixture.nativeElement.textContent).toContain('Exportar mi agenda');

    const downloadClick = vi.spyOn(HTMLAnchorElement.prototype, 'click')
      .mockImplementation(function (this: HTMLAnchorElement) {
        expect(this.download).toBe(`citas-valentina-pabon-${availableDate}.csv`);
      });
    component.exportAppointments();
    expect(exportarAgendaMedico).toHaveBeenCalledWith(availableDate, 'agenda');
    expect(downloadClick).toHaveBeenCalledOnce();
    downloadClick.mockRestore();
  });

  it('requests scheduler appointments and calendar for the history route', async () => {
    roles = ['AGENDADOR'];
    routeData.seccion = 'historial';
    fixture.destroy();
    fixture = TestBed.createComponent(Agenda);
    component = fixture.componentInstance;
    fixture.detectChanges();
    await fixture.whenStable();

    const month = `${component.calendarMonth.getFullYear()}-${String(component.calendarMonth.getMonth() + 1).padStart(2, '0')}`;
    expect(component.seccion()).toBe('historial');
    expect(getFechasAgenda).toHaveBeenLastCalledWith(month, undefined, 'historial');
    expect(getAgenda).toHaveBeenLastCalledWith(undefined, undefined, 'historial');
  });

  it('exports scheduler appointments using the history section', async () => {
    roles = ['AGENDADOR'];
    routeData.seccion = 'historial';
    fixture.destroy();
    fixture = TestBed.createComponent(Agenda);
    component = fixture.componentInstance;
    fixture.detectChanges();
    await fixture.whenStable();

    const date = '2099-01-12';
    component.selectedProfessional = '12';
    component.selectedDate = date;
    const downloadClick = vi.spyOn(HTMLAnchorElement.prototype, 'click')
      .mockImplementation(() => {});

    component.exportAppointments();

    expect(exportarAgenda).toHaveBeenCalledWith(12, date, 'historial');
    expect(downloadClick).toHaveBeenCalledOnce();
    downloadClick.mockRestore();
  });

  it('removes an appointment when its updated state leaves the current section', async () => {
    roles = ['AGENDADOR'];
    fixture.destroy();
    fixture = TestBed.createComponent(Agenda);
    component = fixture.componentInstance;
    fixture.detectChanges();
    await fixture.whenStable();

    const appointment = {
      id: 1,
      paciente: 1,
      medico: 1,
      fecha_hora: '2026-10-12T08:00:00-05:00',
      estado: 'PROGRAMADA',
    };
    component.appointments.set([appointment]);
    component.updateAppointment({ ...appointment, estado: 'ATENDIDA' });

    expect(component.appointments()).toEqual([]);
  });

  it('moves an attended appointment from Agenda into Historial', async () => {
    roles = ['AGENDADOR'];
    const appointment: Cita = {
      id: 18,
      paciente: 5,
      medico: 3,
      fecha_hora: '2099-01-05T10:00:00-05:00',
      estado: 'PROGRAMADA',
    };
    const attendedAppointment: Cita = {
      ...appointment,
      estado: 'ATENDIDA',
    };
    getAgenda
      .mockReturnValueOnce(of({ cantidad: 1, resultados: [appointment] }))
      .mockReturnValueOnce(of({ cantidad: 1, resultados: [attendedAppointment] }));

    routeData.seccion = 'agenda';
    fixture.destroy();
    fixture = TestBed.createComponent(Agenda);
    component = fixture.componentInstance;
    fixture.detectChanges();
    await fixture.whenStable();

    expect(component.seccion()).toBe('agenda');
    expect(component.appointments()).toEqual([appointment]);
    expect(fixture.nativeElement.querySelector('.appointment-row .status-pill').textContent.trim())
      .toBe('PROGRAMADA');

    component.updateAppointment(attendedAppointment);
    fixture.detectChanges();

    expect(component.appointments()).toEqual([]);
    expect(fixture.nativeElement.querySelector('.appointment-row')).toBeNull();

    routeData.seccion = 'historial';
    fixture.destroy();
    fixture = TestBed.createComponent(Agenda);
    component = fixture.componentInstance;
    fixture.detectChanges();
    await fixture.whenStable();

    expect(component.seccion()).toBe('historial');
    expect(component.appointments()).toEqual([attendedAppointment]);
    expect(fixture.nativeElement.querySelector('.appointment-row .status-pill').textContent.trim())
      .toBe('ATENDIDA');
    expect(getAgenda).toHaveBeenLastCalledWith(undefined, undefined, 'historial');
  });

  it('filters scheduler calendar by selected professional and shows CSV export only with both filters', () => {
    roles = ['AGENDADOR'];
    getMedicos.mockReturnValue(of([{ persona: 12, estado: 'ACTIVO' }]));
    getPersonas.mockReturnValue(of([{
      id: 12,
      primer_nombre: 'Carlos',
      primer_apellido: 'Medico',
    }]));
    fixture.destroy();
    fixture = TestBed.createComponent(Agenda);
    component = fixture.componentInstance;
    fixture.detectChanges();

    const month = `${component.calendarMonth.getFullYear()}-${String(component.calendarMonth.getMonth() + 1).padStart(2, '0')}`;
    expect(component.isSchedulerOnly).toBe(true);
    expect(getFechasAgenda).toHaveBeenCalledWith(month, undefined, 'agenda');
    expect(fixture.nativeElement.querySelector('.export-button')).toBeNull();

    component.selectedProfessional = '12';
    component.onProfessionalChange();
    expect(getFechasAgenda).toHaveBeenLastCalledWith(month, 12, 'agenda');
    expect(component.availableAppointmentDates().has(`${month}-12`)).toBe(true);

    fixture.nativeElement.querySelector('.calendar-trigger').click();
    fixture.detectChanges();
    const appointmentDay = fixture.nativeElement.querySelector(
      `.calendar-day[aria-label="${month}-12, tiene citas"]`,
    ) as HTMLButtonElement;
    appointmentDay.click();
    fixture.detectChanges();
    expect(component.selectedDate).toBe(`${month}-12`);
    expect(getAgenda).toHaveBeenLastCalledWith(12, `${month}-12`, 'agenda');
    expect(fixture.nativeElement.querySelector('.export-button')).not.toBeNull();
    expect(fixture.nativeElement.textContent).toContain('Exportar CSV');

    const downloadClick = vi.spyOn(HTMLAnchorElement.prototype, 'click')
      .mockImplementation(function (this: HTMLAnchorElement) {
        expect(this.download).toBe(`citas-carlos-medico-${month}-12.csv`);
      });
    component.exportAppointments();
    expect(exportarAgenda).toHaveBeenCalledWith(12, `${month}-12`, 'agenda');
    expect(downloadClick).toHaveBeenCalledOnce();
  });

  it('filters scheduler professional options by name and document', () => {
    roles = ['AGENDADOR'];
    getMedicos.mockReturnValue(of([
      { persona: 12, estado: 'ACTIVO', tipo_profesional: 'MEDICO' },
      { persona: 13, estado: 'ACTIVO', tipo_profesional: 'TERAPISTA' },
    ]));
    getPersonas.mockReturnValue(of([
      { id: 12, primer_nombre: 'Carlos', primer_apellido: 'Medico', dni: 12345678 },
      { id: 13, primer_nombre: 'María', primer_apellido: 'Ruiz', dni: 87654321 },
    ]));
    fixture.destroy();
    fixture = TestBed.createComponent(Agenda);
    fixture.detectChanges();

    const input = fixture.nativeElement.querySelector(
      '#agenda-professional',
    ) as HTMLInputElement;
    input.value = '876543';
    input.dispatchEvent(new Event('input'));
    fixture.detectChanges();

    const options = fixture.nativeElement.querySelectorAll(
      '#agenda-professional-options [role="option"]',
    ) as NodeListOf<HTMLElement>;
    expect(options).toHaveLength(1);
    expect(options[0].textContent).toContain('María Ruiz');
  });

  it('uses the custom date picker for the administrator agenda filter', async () => {
    roles = ['ADMIN'];
    fixture.destroy();
    fixture = TestBed.createComponent(Agenda);
    component = fixture.componentInstance;
    fixture.detectChanges();
    await fixture.whenStable();

    const now = new Date();
    const month = `${now.getFullYear()}-${String(now.getMonth() + 1).padStart(2, '0')}`;
    const date = `${month}-12`;
    expect(getFechasAgenda).toHaveBeenLastCalledWith(month, undefined, 'agenda');
    fixture.nativeElement.querySelector('[aria-label="Filtrar agenda por fecha"]').click();
    fixture.detectChanges();
    expect(
      (fixture.nativeElement.querySelector(
        `#admin-agenda-date-calendar [aria-label="${month}-15, sin citas"]`,
      ) as HTMLButtonElement).disabled,
    ).toBe(true);
    fixture.nativeElement.querySelector(
      `#admin-agenda-date-calendar [aria-label="${date}, tiene citas"]`,
    ).click();
    fixture.detectChanges();

    expect(component.selectedDate).toBe(date);
    fixture.nativeElement.querySelector('.filter-bar .primary-button').click();
    expect(getAgenda).toHaveBeenLastCalledWith(undefined, date, 'agenda');
  });

  it('lets an agendador search a patient by ID and displays appointment history', async () => {
    roles = ['AGENDADOR'];
    fixture.destroy();
    fixture = TestBed.createComponent(Agenda);
    component = fixture.componentInstance;
    fixture.detectChanges();
    await fixture.whenStable();

    expect(fixture.nativeElement.textContent).toContain('Consultar paciente');
    const patientHistory = fixture.nativeElement.querySelector('.patient-history-entry') as HTMLElement;
    const filters = fixture.nativeElement.querySelector('.filter-bar') as HTMLElement;
    const results = fixture.nativeElement.querySelector('.table-section') as HTMLElement;
    expect(patientHistory.compareDocumentPosition(filters) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy();
    expect(filters.compareDocumentPosition(results) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy();
    fixture.nativeElement.querySelector('.patient-history-entry button').click();
    fixture.detectChanges();
    expect(fixture.nativeElement.querySelector('[role="dialog"]')).not.toBeNull();

    component.patientDocument = ' 10000001 ';
    component.searchPatientHistory();
    fixture.detectChanges();

    expect(getHistorialPaciente).toHaveBeenCalledWith('10000001');
    expect(fixture.nativeElement.textContent).toContain('Ana Paciente');
    expect(fixture.nativeElement.textContent).toContain('Carlos Medico');
    expect(fixture.nativeElement.textContent).toContain('Programada');
  });

  it('shows the API error when a patient cannot be found by ID', async () => {
    roles = ['AGENDADOR'];
    getHistorialPaciente.mockReturnValue(throwError(() => ({
      error: { detail: 'No se encontró un paciente con esa cédula.' },
    })));
    fixture.destroy();
    fixture = TestBed.createComponent(Agenda);
    component = fixture.componentInstance;
    fixture.detectChanges();
    await fixture.whenStable();

    component.openPatientHistory();
    component.patientDocument = '10000001';
    component.searchPatientHistory();
    fixture.detectChanges();

    expect(getHistorialPaciente).toHaveBeenCalledWith('10000001');
    expect(component.isSearchingPatient()).toBe(false);
    expect(fixture.nativeElement.textContent).toContain(
      'No se encontró un paciente con esa cédula.',
    );
  });

  it('shows a clear message when patient ID contains non-digits', async () => {
    roles = ['AGENDADOR'];
    fixture.destroy();
    fixture = TestBed.createComponent(Agenda);
    component = fixture.componentInstance;
    fixture.detectChanges();
    await fixture.whenStable();

    component.openPatientHistory();
    component.patientDocument = 'ABC123';
    component.searchPatientHistory();
    fixture.detectChanges();

    expect(getHistorialPaciente).not.toHaveBeenCalled();
    expect(fixture.nativeElement.textContent).toContain(
      'Escribe una cédula válida usando solo números.',
    );
  });

  it('suggests matching patient documents and supports keyboard selection', async () => {
    roles = ['AGENDADOR'];
    fixture.destroy();
    fixture = TestBed.createComponent(Agenda);
    component = fixture.componentInstance;
    fixture.detectChanges();
    await fixture.whenStable();
    getPacientes.mockReturnValue(of(Array.from({ length: 7 }, (_, index) => ({
      persona: {
        id: index + 1,
        dni: 10000001 + index,
        primer_nombre: `Paciente${index + 1}`,
        primer_apellido: 'Prueba',
      },
    }))));

    component.openPatientHistory();
    await fixture.whenStable();
    component.patientDocument = '100';
    component.onPatientDocumentChange();
    fixture.detectChanges();

    const inputGroup = fixture.nativeElement.querySelector('.input-group') as HTMLElement;
    const suggestions = fixture.nativeElement.querySelector('.patient-suggestions') as HTMLElement;
    expect(suggestions.querySelectorAll('[role="option"]')).toHaveLength(6);
    expect(inputGroup.compareDocumentPosition(suggestions) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy();

    const suggestion = fixture.nativeElement.querySelector(
      '[role="option"]',
    ) as HTMLButtonElement;
    expect(suggestion.textContent).toContain('10000001');
    expect(suggestion.textContent).toContain('Paciente1 Prueba');

    component.onPatientSuggestionKeydown(new KeyboardEvent('keydown', { key: 'ArrowDown' }));
    component.onPatientSuggestionKeydown(new KeyboardEvent('keydown', { key: 'Enter' }));
    fixture.detectChanges();

    expect(component.patientDocument).toBe('10000001');
    expect(component.isPatientSuggestionsOpen()).toBe(false);
    component.searchPatientHistory();
    expect(getHistorialPaciente).toHaveBeenCalledWith('10000001');
  });

  it('lets a doctor open patient lookup and view appointment history', async () => {
    roles = ['MEDICO'];
    fixture.destroy();
    fixture = TestBed.createComponent(Agenda);
    component = fixture.componentInstance;
    fixture.detectChanges();
    await fixture.whenStable();

    expect(fixture.nativeElement.textContent).toContain('Consultar paciente');
    fixture.nativeElement.querySelector('.patient-history-entry button').click();
    fixture.detectChanges();
    component.patientDocument = '10000001';
    component.searchPatientHistory();
    fixture.detectChanges();

    expect(getHistorialPaciente).toHaveBeenCalledWith('10000001');
    expect(fixture.nativeElement.querySelector('[role="dialog"]')).not.toBeNull();
    expect(fixture.nativeElement.textContent).toContain('Ana Paciente');
    expect(fixture.nativeElement.textContent).toContain('Carlos Medico');
  });
});
