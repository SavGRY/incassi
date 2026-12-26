import {provideHttpClient} from '@angular/common/http';
import {HttpTestingController, provideHttpClientTesting} from '@angular/common/http/testing';
import {Component} from '@angular/core';
import {type ComponentFixture, TestBed} from '@angular/core/testing';
import {ConfirmationService, MessageService} from '@openng/optimus-ui/api';
import {ConfirmDialog} from '@openng/optimus-ui/confirmdialog';
import {Toast} from '@openng/optimus-ui/toast';
import type {IncassiDocument} from '../../models/document';
import {DELETE_INCASSO_ERRORS, DOWNLOAD_ERRORS} from '../utils';
import {DocumentActions} from './document-actions';

const INCASSO_URL = 'http://localhost:8000/api/v1/incassi/3';

/** What a page has to give to the menus. */
@Component({
  imports: [DocumentActions, ConfirmDialog, Toast],
  template: `
    <app-document-actions [document]="busta" />
    <p-confirmdialog />
    <p-toast />
  `,
  providers: [ConfirmationService, MessageService],
})
class TestPage {
  busta: IncassiDocument = {
    id: 7,
    incasso_id: 3,
    type_of_media: 'busta',
    creation_date: '2026-09-29T10:15:00',
    payments_count: 1,
    total: 80,
  };
}

describe('DocumentActions', () => {
  let fixture: ComponentFixture<TestPage>;
  let httpMock: HttpTestingController;

  // The menu and the dialog are on the body, outside the fixture.
  const entries = () => [...document.querySelectorAll<HTMLElement>('.p-menu-item-link')];
  const answer = (button: 'accept' | 'reject') => {
    document.querySelector<HTMLButtonElement>(`.p-confirmdialog-${button}-button`)?.click();
    fixture.detectChanges();
  };
  const alertText = () => document.querySelector('p-toast [role="alert"]')?.textContent;

  const openMenu = () => {
    fixture.nativeElement.querySelector('button[aria-label="Azioni sul documento"]').click();
    fixture.detectChanges();
  };
  const choose = (label: string) => {
    openMenu();
    entries()
      .find((entry) => entry.textContent?.trim() === label)
      ?.click();
    fixture.detectChanges();
  };

  beforeEach(async () => {
    await TestBed.configureTestingModule({
      imports: [TestPage],
      providers: [provideHttpClient(), provideHttpClientTesting()],
    }).compileComponents();
    httpMock = TestBed.inject(HttpTestingController);
    fixture = TestBed.createComponent(TestPage);
    fixture.detectChanges();
  });

  afterEach(() => httpMock.verify());

  it('offers the download and the deletion', () => {
    expect(entries()).toEqual([]);

    openMenu();

    expect(entries().map((entry) => entry.textContent?.trim())).toEqual(['Scarica', 'Elimina']);
  });

  it('downloads the document', () => {
    choose('Scarica');

    // Left without an answer: saving the file is up to the service spec.
    httpMock.expectOne(`${INCASSO_URL}/documents?type_of_download=busta`);
  });

  it.each([
    [404, DOWNLOAD_ERRORS[404]],
    [500, 'Non è stato possibile scaricare il documento. Riprova.'],
  ])('says when the download fails with a %i', async (status, message) => {
    choose('Scarica');
    httpMock
      .expectOne(`${INCASSO_URL}/documents?type_of_download=busta`)
      .flush(new Blob(), {status, statusText: 'Error'});

    await vi.waitFor(() => {
      fixture.detectChanges();
      expect(alertText()).toContain(message);
    });
  });

  it('deletes the incasso once confirmed, and says so', async () => {
    choose('Elimina');
    httpMock.expectNone(INCASSO_URL);
    answer('accept');

    const request = httpMock.expectOne(INCASSO_URL);
    expect(request.request.method).toBe('DELETE');
    request.flush(null, {status: 204, statusText: 'No Content'});

    await vi.waitFor(() => {
      fixture.detectChanges();
      expect(alertText()).toContain('Incasso #3 eliminato.');
    });
  });

  it('deletes nothing when the user changes their mind', () => {
    choose('Elimina');
    answer('reject');

    httpMock.expectNone(INCASSO_URL);
  });

  it('says to try again when the backend fails', async () => {
    choose('Elimina');
    answer('accept');
    httpMock.expectOne(INCASSO_URL).flush(null, {status: 500, statusText: 'Internal Server Error'});

    await vi.waitFor(() => {
      fixture.detectChanges();
      expect(alertText()).toContain("Non è stato possibile eliminare l'incasso. Riprova.");
    });
  });

  it('says when the incasso is already gone', async () => {
    choose('Elimina');
    answer('accept');
    httpMock.expectOne(INCASSO_URL).flush(null, {status: 404, statusText: 'Not Found'});

    await vi.waitFor(() => {
      fixture.detectChanges();
      expect(alertText()).toContain(DELETE_INCASSO_ERRORS[404]);
    });
  });
});
