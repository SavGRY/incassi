import {provideHttpClient} from '@angular/common/http';
import {HttpTestingController, provideHttpClientTesting} from '@angular/common/http/testing';
import {ApplicationRef} from '@angular/core';
import {TestBed} from '@angular/core/testing';
import type {IncassiDocument} from '../models/document';
import {DocumentService} from './document-service';

const LIST_URL = 'http://localhost:8000/api/v1/incassi/documents';

const SCAN: IncassiDocument = {
  id: 8,
  incasso_id: 3,
  type_of_media: 'scan',
  creation_date: '2026-09-29T10:15:00',
  payments_count: 2,
  total: 200.5,
};
const BUSTA: IncassiDocument = {...SCAN, id: 7, type_of_media: 'busta', payments_count: 1, total: 80};

describe('DocumentService', () => {
  let httpMock: HttpTestingController;

  const load = (limit?: number) =>
    TestBed.runInInjectionContext(() => TestBed.inject(DocumentService).getDocuments(limit));
  const settle = () => TestBed.inject(ApplicationRef).whenStable();

  beforeEach(() => {
    TestBed.configureTestingModule({providers: [provideHttpClient(), provideHttpClientTesting()]});
    httpMock = TestBed.inject(HttpTestingController);
  });

  afterEach(() => httpMock.verify());

  it('asks for the latest documents', async () => {
    const documents = load(10);
    TestBed.tick();

    httpMock.expectOne(`${LIST_URL}?limit=10`).flush([SCAN, BUSTA]);

    await settle();
    expect(documents()).toEqual([SCAN, BUSTA]);
  });

  it('asks for every document without a limit', async () => {
    const documents = load();
    TestBed.tick();

    httpMock.expectOne(LIST_URL).flush([]);

    await settle();
    expect(documents()).toEqual([]);
  });

  it('shows no documents when the load fails', async () => {
    const documents = load();
    TestBed.tick();

    httpMock.expectOne(LIST_URL).flush({detail: 'boom'}, {status: 500, statusText: 'Server Error'});

    await settle();
    expect(documents()).toEqual([]);
  });

  describe('once an incasso is deleted', () => {
    const INCASSI_URL = 'http://localhost:8000/api/v1/incassi';
    const OTHER: IncassiDocument = {...BUSTA, id: 9, incasso_id: 4};
    const OLDER: IncassiDocument = {...BUSTA, id: 2, incasso_id: 1};

    const answerList = async (documents: IncassiDocument[] | null) => {
      TestBed.tick();
      const request = httpMock.expectOne(`${LIST_URL}?limit=3`);
      if (documents) request.flush(documents);
      else request.flush(null, {status: 500, statusText: 'Server Error'});
      await settle();
    };
    const loadList = async () => {
      const documents = load(3);
      await answerList([OTHER, SCAN, BUSTA]);
      expect(documents()).toEqual([OTHER, SCAN, BUSTA]);
      return documents;
    };
    const remove = (incassoId: number, status = 204) => {
      const deleted = TestBed.inject(DocumentService).deleteIncasso(incassoId);
      const request = httpMock.expectOne(`${INCASSI_URL}/${incassoId}`);
      expect(request.request.method).toBe('DELETE');
      request.flush(null, {status, statusText: 'Answer'});
      return deleted;
    };

    it('leaves all its documents out at once, then fills the free places', async () => {
      const documents = await loadList();

      await remove(3);
      expect(documents()).toEqual([OTHER]);

      await answerList([OTHER, OLDER]);
      expect(documents()).toEqual([OTHER, OLDER]);
    });

    it('keeps the other documents when the loads keep failing', async () => {
      const documents = await loadList();

      await remove(3);
      await answerList(null);
      expect(documents()).toEqual([OTHER]);

      await remove(1);
      await answerList(null);
      expect(documents()).toEqual([OTHER]);
    });

    it('leaves it out when it was already gone, and still rejects', async () => {
      const documents = await loadList();

      await expect(remove(3, 404)).rejects.toMatchObject({status: 404});

      expect(documents()).toEqual([OTHER]);
      await answerList([OTHER]);
    });

    it('keeps it when the backend fails', async () => {
      const documents = await loadList();

      await expect(remove(3, 500)).rejects.toMatchObject({status: 500});
      TestBed.tick();

      expect(documents()).toEqual([OTHER, SCAN, BUSTA]);
    });
  });

  it('saves the PDF of a document', async () => {
    vi.spyOn(URL, 'createObjectURL').mockReturnValue('blob:pdf');
    vi.spyOn(URL, 'revokeObjectURL').mockImplementation(() => {});
    const click = vi.spyOn(HTMLAnchorElement.prototype, 'click').mockImplementation(() => {});

    const saved = TestBed.inject(DocumentService).download(BUSTA);
    httpMock
      .expectOne('http://localhost:8000/api/v1/incassi/3/documents?type_of_download=busta')
      .flush(new Blob(['pdf'], {type: 'application/pdf'}));
    await saved;

    const link = click.mock.contexts[0] as HTMLAnchorElement;
    expect(link.download).toBe('busta_3.pdf');
    expect(link.href).toBe('blob:pdf');
    vi.restoreAllMocks();
  });
});
