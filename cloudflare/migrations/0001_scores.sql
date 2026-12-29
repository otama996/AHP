CREATE TABLE participants (
  member TEXT PRIMARY KEY,
  points INTEGER NOT NULL CHECK(points BETWEEN 0 AND 1000)
);

-- Maintain counts inside the same transaction. Reads scale with distinct
-- scores, not the number of members on the board.
CREATE TABLE buckets (
  points INTEGER PRIMARY KEY,
  n INTEGER NOT NULL CHECK(n >= 0)
);

CREATE TRIGGER joined AFTER INSERT ON participants BEGIN
  INSERT INTO buckets VALUES (NEW.points, 1)
    ON CONFLICT(points) DO UPDATE SET n = n + 1;
END;

CREATE TRIGGER changed AFTER UPDATE OF points ON participants
WHEN OLD.points <> NEW.points BEGIN
  UPDATE buckets SET n = n - 1 WHERE points = OLD.points;
  INSERT INTO buckets VALUES (NEW.points, 1)
    ON CONFLICT(points) DO UPDATE SET n = n + 1;
END;

CREATE TRIGGER withdrawn AFTER DELETE ON participants BEGIN
  UPDATE buckets SET n = n - 1 WHERE points = OLD.points;
END;
