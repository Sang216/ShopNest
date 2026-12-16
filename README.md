# ShopNest

Product catalog backend built with Spring Boot.

## Tech Stack

- Java 17, Spring Boot 4.1.1, Maven (single module)
- Spring Data JPA / Hibernate (MySQL), Spring Web (REST), Spring REST Client
- Lombok for boilerplate

## Architecture

Single-module Spring Boot app under `com.shopnest.productcatalog`, organized into feature packages:

- `controller` - REST endpoints
- `service` - business logic (`IProductService` interface + `StorageProductService` `@Primary` + `DummyProductService` supplier; `ProductImportService` for imports)
- `repository` - Spring Data JPA repositories
- `model` - JPA entities (`BaseEntity`, `Product`, `Category`, `State`) and DTOs
- `security` - `TokenValidationFilter` for auth

Flow: controllers -> services -> repositories. Product data lives in MySQL; the dummyjson.com API acts as a supplier feed, and `POST /internal/products/import` copies supplier products into storage.

## Getting Started

Requires environment variables (see `src/main/resources/application.properties`):

- `GROQ_API_KEY` - Groq LLM key for pitch generation
- `DB_PASSWORD` - MySQL password
- `AUTH_SERVICE_URL` - auth service base URL (defaults to `http://localhost:8081`)

Datasource: MySQL `localhost:3306`, database `productcatalog`, user `root`. Hibernate `ddl-auto=update` auto-creates the schema.

## Running

```bash
./mvnw spring-boot:run
```

## API Endpoints

### Products (`/products`)

| Method | Path | Description |
|---|---|---|
| GET | `/products` | List all products |
| GET | `/products/{id}` | Get product by ID |
| GET | `/products/{id}/pitch` | Generate LLM push notification pitch for a product |
| POST | `/products` | Create product |
| PUT | `/products/{id}` | Update product |
| PATCH | `/products/{id}` | Partial update product |
| DELETE | `/products/{id}` | Soft delete product (sets `State.INACTIVE`) |
| GET | `/products?minPrice=&maxPrice=&pageable` | Search products by price range with pagination |

### Internal

| Method | Path | Description |
|---|---|---|
| POST | `/internal/products/import` | Import products from dummyjson.com supplier |

### Categories

| Method | Path | Description |
|---|---|---|
| GET | `/categories/{category}` | Get average price for a category |

## Authentication

All mutating endpoints require a Bearer token validated via the auth service (`{AUTH_SERVICE_URL}/auth/validateToken`). `DELETE` additionally requires the `ADMIN` role.

## Testing

```bash
./mvnw test
```

Only test: `ProductCatalogApplicationTests.contextLoads` (full Spring context). Requires a running MySQL instance and the env vars above.

## Local import and authentication check

With Python 3, Java, and MySQL 8 (`mysqld`) on PATH, package both sibling projects and run the check explicitly from ShopNest in PowerShell.

```powershell
.\mvnw.cmd clean compile package -DskipTests
Push-Location ..\UserAuthService
.\mvnw.cmd clean compile package -DskipTests
Pop-Location
python tools/check_import.py
```

The script starts temporary MySQL and both services on loopback ports. It uses a local two-product supplier fixture. Set `$env:SHOPNEST_RUN_UNIT_TESTS='1'` to also run ShopNest Maven tests on a separate temporary schema.

Verified on December 15, 2026. JWKS returned HTTP 200 with an RSA signing key. Anonymous import returned 401 and the catalog was empty. With a newly registered USER token, POST `/internal/products/import` returned HTTP 200 with body `Imported 2 products`. GET `/products` returned HTTP 200 with Cedar bowl and Glass cup, distinct UUIDs, and matching names, prices, descriptions, category names, and image URLs.
