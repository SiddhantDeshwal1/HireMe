import test from 'node:test';
import assert from 'node:assert/strict';
import { buildFiltersFromParams, serializeFilters, safeReturnHref } from './jobNavigation.ts';

const parse = query => buildFiltersFromParams(new URLSearchParams(query), ['TypeScript']);

test('excluding undisclosed salaries survives a reload and filter round trip', () => {
  const filters = parse('include_no_salary=false&min_salary=80000&currency=EUR');
  const reloaded = buildFiltersFromParams(serializeFilters(filters), filters.resumeSkills);
  assert.equal(reloaded.includeNoSalary, false);
  assert.equal(reloaded.includePayNotMentioned, false);
  assert.equal(reloaded.minSalary, 80000);
  assert.equal(reloaded.currency, 'EUR');
});

test('default search includes undisclosed salaries without requiring a query flag', () => {
  assert.equal(parse('').includeNoSalary, true);
  assert.equal(serializeFilters(parse('')).has('include_no_salary'), false);
});

test('compound city names and multiple locations remain separate after reload', () => {
  const filters = parse('locations=Bengaluru%2C%20India%7CLondon%2C%20UK');
  assert.deepEqual(filters.locations, ['Bengaluru, India', 'London, UK']);
  assert.deepEqual(buildFiltersFromParams(serializeFilters(filters), []).locations, filters.locations);
  assert.deepEqual(parse('location=Bengaluru%2C%20India').locations, ['Bengaluru, India']);
});

test('zero-year and extended experience ceilings survive the URL round trip', () => {
  for (const maximum of [0, 1, 15, 25]) {
    const filters = parse(`max_exp=${maximum}&include_unmentioned_exp=false`);
    const reloaded = buildFiltersFromParams(serializeFilters(filters), []);
    assert.equal(reloaded.maxExperience, maximum);
    assert.equal(reloaded.includeUnmentionedExp, false);
  }
});

test('resume, salary, company, skills, work and pagination filters survive reload', () => {
  const filters = parse('search=engineer&page=3&limit=50&sort_by=salary&date_posted=7d&work_setup=remote,hybrid&job_type=contract&experience_level=senior&min_exp=5&max_exp=10&min_salary=100000&max_salary=200000&remote_eligible=true&skills=Go,React&company=Amazon,Google&match_profile=true');
  assert.deepEqual(buildFiltersFromParams(serializeFilters(filters), ['TypeScript']), filters);
});

test('legacy student query parameters are ignored and not serialized', () => {
  const filters = parse('is_student=true&student_optional=true&grad_years=2026,2027&degrees=Bachelors,Masters');
  assert.equal(filters.isStudent, undefined);
  const serialized = serializeFilters(filters);
  assert.equal(serialized.has('is_student'), false);
  assert.equal(serialized.has('grad_years'), false);
  assert.equal(serialized.has('degrees'), false);
  assert.equal(serialized.has('student_optional'), false);
});

test('legacy query aliases are accepted and normalized', () => {
  const filters = parse('q=designer&sort=date&work_arrangement=hybrid&employment_type=full-time&companies=Figma&match_resume=true');
  assert.equal(filters.searchQuery, 'designer');
  assert.equal(filters.sortBy, 'newest');
  assert.deepEqual(filters.workSetups, ['hybrid']);
  assert.deepEqual(filters.jobTypes, ['full-time']);
  assert.deepEqual(filters.companies, ['Figma']);
  assert.equal(filters.matchResume, true);
});

test('job selection does not become a feed filter', () => {
  assert.deepEqual(parse('search=engineer&job=one'), parse('search=engineer&job=two'));
  assert.equal(serializeFilters(parse('job=one')).has('job'), false);
});

test('return navigation accepts supported lists and rejects external or unknown destinations', () => {
  for (const path of ['/explore?search=Go&page=2', '/my-career?tab=saved', '/saved-roles?search=Amazon', '/history', '/dashboard?company=Google']) assert.equal(safeReturnHref(path), path);
  for (const path of [null, '', 'https://example.com', '//example.com', 'javascript:alert(1)', '/admin', '/explore/../admin', '/explore\\evil']) assert.equal(safeReturnHref(path), '/explore');
});
