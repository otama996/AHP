CREATE TABLE model_entries (
  member TEXT NOT NULL, model TEXT NOT NULL,
  first_n INTEGER NOT NULL CHECK(first_n BETWEEN 0 AND 10000),
  solved INTEGER NOT NULL CHECK(solved BETWEEN 0 AND first_n),
  checked INTEGER NOT NULL CHECK(checked BETWEEN solved AND 10000),
  errors INTEGER NOT NULL CHECK(errors BETWEEN 0 AND checked - solved),
  timed INTEGER NOT NULL CHECK(timed BETWEEN 0 AND 10000),
  ms INTEGER NOT NULL CHECK(ms BETWEEN 0 AND 86400000 * timed),
  PRIMARY KEY(member, model)
);

CREATE TABLE model_totals (
  model TEXT PRIMARY KEY, contributors INTEGER NOT NULL CHECK(contributors >= 0),
  first_n INTEGER NOT NULL, solved INTEGER NOT NULL, checked INTEGER NOT NULL,
  errors INTEGER NOT NULL, timed INTEGER NOT NULL, ms INTEGER NOT NULL
);

CREATE TRIGGER model_joined AFTER INSERT ON model_entries BEGIN
  INSERT INTO model_totals VALUES (NEW.model, 1, NEW.first_n, NEW.solved, NEW.checked, NEW.errors, NEW.timed, NEW.ms)
    ON CONFLICT(model) DO UPDATE SET contributors = contributors + 1, first_n = first_n + NEW.first_n,
    solved = solved + NEW.solved, checked = checked + NEW.checked, errors = errors + NEW.errors,
    timed = timed + NEW.timed, ms = ms + NEW.ms;
END;

CREATE TRIGGER model_withdrawn AFTER DELETE ON model_entries BEGIN
  UPDATE model_totals SET contributors = contributors - 1, first_n = first_n - OLD.first_n,
    solved = solved - OLD.solved, checked = checked - OLD.checked, errors = errors - OLD.errors,
    timed = timed - OLD.timed, ms = ms - OLD.ms WHERE model = OLD.model;
  DELETE FROM model_totals WHERE model = OLD.model AND contributors = 0;
END;
