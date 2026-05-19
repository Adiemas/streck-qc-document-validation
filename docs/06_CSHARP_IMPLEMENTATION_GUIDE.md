# 06 — C# Implementation Guide
## Streck QC Document Verification System

> Purpose of this file: Reference implementation in C# / .NET 9, framed for a Python developer. Ethan is more comfortable in Python; his team has C# and TypeScript engineers. This file is the bridge between the two worlds. Every section opens with a Python parallel so the mental mapping is obvious, then shows the idiomatic C# equivalent. Future Claude sessions should use this file when generating C# code for the project and should explicitly call out Python-to-C# concept maps when helpful.

---

## 1. Why a C# Implementation Exists

The Python implementation (file 05) is the fast-iteration path for the POC. But Streck's broader engineering team is predominantly C# and TypeScript. If the project moves into production owned by that team, a C# port keeps maintenance localized to the people who'll do it.

**The two implementations share:**
- The exact same architecture (`03_SYSTEM_ARCHITECTURE.md`)
- The exact same data model (`04_DATA_MODELS_AND_SCHEMAS.md`)
- The exact same validation rules YAML (`config/validation_rules.yaml`)
- The exact same database schema
- The exact same Claude API behavior (just a different SDK)

**They differ in:**
- Language syntax
- Web framework (FastAPI ↔ ASP.NET Core)
- ORM (SQLAlchemy ↔ EF Core)
- Async libraries
- Package names

The decision of "Python or C# for production" is **still open**. Pick after the POC is validated.

---

## 2. Mental Model Bridge — Python ↔ C#

Before any code, this orientation matters. If a Python developer reads C# without these mappings in mind, everything looks weird; with them, it just looks verbose.

| Concept | Python | C# | Notes |
|---|---|---|---|
| Project file | `pyproject.toml` | `*.csproj` (XML) | Both declare deps + metadata |
| Install dep | `pip install foo` | `dotnet add package Foo` | NuGet ≈ PyPI |
| Virtual env | `python -m venv .venv` | Implicit — each project is isolated | No venvs in .NET |
| Run web app | `uvicorn app.main:app` | `dotnet run` | Built-in Kestrel server |
| Web framework | FastAPI | ASP.NET Core | Same conceptual layers |
| Data validation | Pydantic `BaseModel` | `record` + DataAnnotations / FluentValidation | Records ≈ frozen dataclasses w/ value equality |
| ORM | SQLAlchemy | Entity Framework Core | Both support async, migrations |
| Async/await | `async def` + `await` | `async Task<T>` + `await` | Identical concept; `Task<T>` ≈ `Coroutine[T]` |
| Concurrent gather | `asyncio.gather(...)` | `Task.WhenAll(...)` | Same semantics |
| Retry | `tenacity` | `Polly` | Both have decorators/builders |
| HTTP client | `httpx` | `HttpClient` | |
| YAML | `pyyaml` | `YamlDotNet` | |
| Testing | `pytest` | `xUnit` / `NUnit` | `[Fact]` ≈ test function; `[Theory]` ≈ `@parametrize` |
| Logging | `structlog` | `Serilog` / `ILogger` | |
| Anthropic SDK | `anthropic` | `Anthropic.SDK` | Both official |
| CLI library | `click` | `System.CommandLine` | |
| PDF library | `PyMuPDF` (fitz) | `PdfPig` + `iText7` | |
| Type hints | Optional, runtime-validated | Mandatory, compile-time-validated | The big difference |
| Null handling | `Optional[X]` | `X?` (nullable reference) | Compiler enforces |
| DI | `Depends(...)` | Built-in `IServiceCollection` | Constructor injection |
| Background job | RQ / custom worker | `BackgroundService` (`IHostedService`) | Built into ASP.NET |

**Key conceptual differences:**

1. **C# is statically typed at compile time.** Pydantic catches type errors at runtime; C# catches them before the program runs. Different feedback loop.

2. **Everything lives in a `namespace`.** Analogous to a Python package, declared at the top of every file.

3. **Async returns `Task<T>` explicitly.** `Task<T>` ≈ `Awaitable[T]` in Python. You can't just call an `async` method without awaiting it (well, you can, but the compiler warns).

4. **Dependency injection is built into the framework.** You register services in `Program.cs` at startup; ASP.NET hands them to your controllers automatically. FastAPI's `Depends()` is the same idea but per-route.

5. **Interfaces (`IFoo`) are first-class.** The C# convention is to prefix interfaces with `I`. Python uses Protocols or ABCs for the same idea but less ceremoniously.

6. **Records are immutable by default.** Once constructed, properties can't change. Closest Python analog: a frozen dataclass.

---

## 3. Recommended Project Layout (Clean Architecture)

```
Streck.QC/
├── Streck.QC.sln                              # Solution file (groups projects)
│
├── src/
│   ├── Streck.QC.Api/                         # Web API entry (≈ app/main.py)
│   │   ├── Program.cs                         # Startup, DI, middleware
│   │   ├── Controllers/
│   │   │   ├── VerificationsController.cs     # ≈ routers/uploads.py + verifications.py
│   │   │   ├── FieldResultsController.cs      # ≈ routers/field_results.py
│   │   │   └── FilesController.cs             # ≈ routers/files.py
│   │   ├── Middleware/
│   │   │   └── JobContextMiddleware.cs        # ≈ middleware/context.py
│   │   ├── appsettings.json                   # ≈ config.py + .env
│   │   ├── appsettings.Development.json
│   │   └── Streck.QC.Api.csproj
│   │
│   ├── Streck.QC.Application/                 # Application services (≈ services/)
│   │   ├── Jobs/
│   │   │   ├── IJobService.cs
│   │   │   └── JobService.cs
│   │   ├── Extraction/
│   │   │   ├── IExtractionService.cs
│   │   │   └── ExtractionService.cs
│   │   ├── Normalization/
│   │   │   └── Normalizer.cs                  # Pure static methods
│   │   ├── Validation/
│   │   │   ├── IValidationEngine.cs
│   │   │   ├── ValidationEngine.cs
│   │   │   └── RuleLoader.cs                  # Hot-reload via FileSystemWatcher
│   │   ├── Highlighting/
│   │   │   ├── IHighlightService.cs
│   │   │   └── HighlightService.cs
│   │   ├── Notifications/                     # See file 08
│   │   │   ├── INotificationService.cs
│   │   │   ├── StubNotificationService.cs
│   │   │   └── OutlookGraphNotificationService.cs
│   │   ├── Audit/
│   │   │   ├── IAuditService.cs
│   │   │   └── AuditService.cs
│   │   └── Streck.QC.Application.csproj
│   │
│   ├── Streck.QC.Domain/                      # Pure models (≈ models/)
│   │   ├── Models/
│   │   │   ├── ExtractedField.cs
│   │   │   ├── Citation.cs
│   │   │   ├── ProductionOrderExtraction.cs
│   │   │   ├── COCExtraction.cs
│   │   │   ├── CrossDocumentExtraction.cs
│   │   │   ├── FieldResult.cs
│   │   │   └── ValidationReport.cs
│   │   ├── Enums/
│   │   │   ├── FieldStatus.cs
│   │   │   └── ComparisonType.cs
│   │   └── Streck.QC.Domain.csproj
│   │
│   ├── Streck.QC.Infrastructure/              # External system clients
│   │   ├── Anthropic/
│   │   │   ├── IAnthropicClient.cs
│   │   │   └── AnthropicClient.cs
│   │   ├── BlobStorage/
│   │   │   ├── IBlobStore.cs
│   │   │   └── AzureBlobStore.cs
│   │   ├── Persistence/
│   │   │   ├── AppDbContext.cs                # EF Core DbContext
│   │   │   ├── Entities/                      # DB row types
│   │   │   ├── Repositories/                  # Repo classes
│   │   │   └── Migrations/
│   │   ├── Queue/
│   │   │   ├── IJobQueue.cs
│   │   │   └── AzureServiceBusJobQueue.cs
│   │   └── Streck.QC.Infrastructure.csproj
│   │
│   ├── Streck.QC.Workers/                     # Background services
│   │   ├── ExtractionWorker.cs                # ≈ workers/extraction_worker.py
│   │   ├── Program.cs                         # Worker bootstrap
│   │   └── Streck.QC.Workers.csproj
│   │
│   └── Streck.QC.Cli/                         # Developer CLI (see file 07)
│       ├── Program.cs
│       ├── Commands/
│       │   ├── ExtractCommand.cs
│       │   ├── HighlightCommand.cs
│       │   ├── ReplayCommand.cs
│       │   └── ...
│       └── Streck.QC.Cli.csproj
│
├── tests/
│   ├── Streck.QC.UnitTests/
│   ├── Streck.QC.ReplayTests/
│   ├── Streck.QC.ContractTests/
│   └── Streck.QC.IntegrationTests/
│
└── config/                                    # Shared with Python
    ├── validation_rules.yaml
    └── prompts/
```

### Why multiple projects?

This is the conventional "Clean Architecture" or "Onion Architecture" layout. Each project has a defined dependency direction:

- `Api` depends on `Application` + `Infrastructure`
- `Application` depends on `Domain`
- `Infrastructure` depends on `Domain`
- `Domain` depends on nothing

This compile-time enforces architecture rules. You **cannot** accidentally call infrastructure code from the domain layer — the project reference doesn't exist.

In Python, you'd achieve the same with discipline; in C#, it's structural.

---

## 4. Dependencies

```xml
<!-- Streck.QC.Api/Streck.QC.Api.csproj -->
<Project Sdk="Microsoft.NET.Sdk.Web">

  <PropertyGroup>
    <TargetFramework>net9.0</TargetFramework>
    <Nullable>enable</Nullable>
    <ImplicitUsings>enable</ImplicitUsings>
    <TreatWarningsAsErrors>true</TreatWarningsAsErrors>
  </PropertyGroup>

  <ItemGroup>
    <!-- Anthropic SDK (≈ `anthropic` package) -->
    <PackageReference Include="Anthropic.SDK" Version="0.40.0" />

    <!-- Azure -->
    <PackageReference Include="Azure.Storage.Blobs" Version="12.22.0" />
    <PackageReference Include="Azure.Identity" Version="1.13.0" />
    <PackageReference Include="Azure.Messaging.ServiceBus" Version="7.18.0" />

    <!-- Microsoft Graph (for notifications — see file 08) -->
    <PackageReference Include="Microsoft.Graph" Version="5.62.0" />

    <!-- EF Core -->
    <PackageReference Include="Npgsql.EntityFrameworkCore.PostgreSQL" Version="9.0.0" />
    <PackageReference Include="Microsoft.EntityFrameworkCore.Design" Version="9.0.0" />

    <!-- Validation -->
    <PackageReference Include="FluentValidation.AspNetCore" Version="11.3.0" />

    <!-- Auth -->
    <PackageReference Include="Microsoft.AspNetCore.Authentication.JwtBearer" Version="9.0.0" />
    <PackageReference Include="Microsoft.Identity.Web" Version="3.4.0" />

    <!-- Resilience (≈ tenacity) -->
    <PackageReference Include="Polly" Version="8.4.0" />
    <PackageReference Include="Microsoft.Extensions.Http.Polly" Version="9.0.0" />

    <!-- YAML (≈ pyyaml) -->
    <PackageReference Include="YamlDotNet" Version="16.2.0" />

    <!-- Logging (≈ structlog) -->
    <PackageReference Include="Serilog.AspNetCore" Version="8.0.0" />
    <PackageReference Include="Serilog.Sinks.Console" Version="6.0.0" />
    <PackageReference Include="Serilog.Sinks.ApplicationInsights" Version="4.0.0" />

    <!-- OpenTelemetry -->
    <PackageReference Include="OpenTelemetry.Extensions.Hosting" Version="1.10.0" />
    <PackageReference Include="OpenTelemetry.Instrumentation.AspNetCore" Version="1.10.0" />

    <!-- Project refs -->
    <ProjectReference Include="../Streck.QC.Application/Streck.QC.Application.csproj" />
    <ProjectReference Include="../Streck.QC.Infrastructure/Streck.QC.Infrastructure.csproj" />
  </ItemGroup>
</Project>
```

For the CLI project (`Streck.QC.Cli`), add `System.CommandLine`:

```xml
<PackageReference Include="System.CommandLine" Version="2.0.0-beta4.22272.1" />
```

For PDF highlighting in `Streck.QC.Application`:

```xml
<PackageReference Include="UglyToad.PdfPig" Version="0.1.10" />
<PackageReference Include="itext7" Version="9.0.0" />
```

---

## 5. Program.cs — DI Bootstrap

> **Python parallel:** `Program.cs` is `app/main.py` and `app/config.py` merged. Register services into a container at startup; ASP.NET resolves them per-request.

```csharp
// Streck.QC.Api/Program.cs
using Microsoft.EntityFrameworkCore;
using Microsoft.Identity.Web;
using Serilog;
using Streck.QC.Application.Audit;
using Streck.QC.Application.Extraction;
using Streck.QC.Application.Highlighting;
using Streck.QC.Application.Jobs;
using Streck.QC.Application.Notifications;
using Streck.QC.Application.Validation;
using Streck.QC.Infrastructure.Anthropic;
using Streck.QC.Infrastructure.BlobStorage;
using Streck.QC.Infrastructure.Persistence;
using Streck.QC.Infrastructure.Queue;

var builder = WebApplication.CreateBuilder(args);

// ───────────────────── Logging ─────────────────────
builder.Host.UseSerilog((ctx, services, cfg) => cfg
    .ReadFrom.Configuration(ctx.Configuration)
    .Enrich.FromLogContext()
    .WriteTo.Console());

// ───────────────────── EF Core ─────────────────────
builder.Services.AddDbContext<AppDbContext>(opt =>
    opt.UseNpgsql(builder.Configuration.GetConnectionString("Postgres")));

// ───────────────────── Application services ─────────────────────
// AddScoped = one per HTTP request (≈ FastAPI per-request Depends)
// AddSingleton = one for the app's lifetime
// AddTransient = new instance every resolution

builder.Services.AddScoped<IJobService, JobService>();
builder.Services.AddScoped<IExtractionService, ExtractionService>();
builder.Services.AddScoped<IValidationEngine, ValidationEngine>();
builder.Services.AddScoped<IHighlightService, HighlightService>();
builder.Services.AddScoped<IAuditService, AuditService>();

// Hot-reload rule loader as a singleton (file watcher runs in background)
builder.Services.AddSingleton<RuleLoader>();

// ───────────────────── Infrastructure ─────────────────────
builder.Services.AddSingleton<IAnthropicClient, AnthropicClient>();
builder.Services.AddSingleton<IBlobStore, AzureBlobStore>();
builder.Services.AddSingleton<IJobQueue, AzureServiceBusJobQueue>();

// ───────────────────── Notifications (see file 08) ─────────────────────
if (builder.Configuration.GetValue<bool>("Notifications:Enabled"))
{
    builder.Services.AddScoped<INotificationService, OutlookGraphNotificationService>();
    // ... plus GraphServiceClient setup
}
else
{
    builder.Services.AddScoped<INotificationService, StubNotificationService>();
}

// ───────────────────── Auth ─────────────────────
builder.Services.AddAuthentication(JwtBearerDefaults.AuthenticationScheme)
    .AddMicrosoftIdentityWebApi(builder.Configuration.GetSection("AzureAd"));

// ───────────────────── MVC ─────────────────────
builder.Services.AddControllers();
builder.Services.AddEndpointsApiExplorer();
builder.Services.AddSwaggerGen();

builder.Services.AddCors(opt => opt.AddDefaultPolicy(p => p
    .WithOrigins(builder.Configuration.GetSection("Cors:Origins").Get<string[]>() ?? [])
    .AllowAnyHeader()
    .AllowAnyMethod()
    .AllowCredentials()));

// ───────────────────── Build & wire pipeline ─────────────────────
var app = builder.Build();

if (app.Environment.IsDevelopment())
{
    app.UseSwagger();
    app.UseSwaggerUI();
}

app.UseSerilogRequestLogging();
app.UseCors();
app.UseAuthentication();
app.UseAuthorization();
app.MapControllers();
app.MapHealthChecks("/health");

app.Run();
```

### `Program.cs` in Python terms

```python
# Imagine this as Python
container = ServiceContainer()
container.add_scoped(IJobService, JobService)              # ≈ FastAPI Depends
container.add_singleton(IAnthropicClient, AnthropicClient)

if config.notifications_enabled:
    container.add_scoped(INotificationService, OutlookGraphNotificationService)
else:
    container.add_scoped(INotificationService, StubNotificationService)

app = FastAPI(dependency_container=container)
app.include_router(verifications_router)
app.run()
```

Same idea; C# just makes it explicit and the compiler ensures every dependency has a registration.

---

## 6. The Anthropic Client Wrapper

> **Python parallel:** Direct counterpart to `app/integrations/anthropic_client.py`. Same chokepoint, same retries, same caching, same structured-output pattern — different syntax.

```csharp
// Streck.QC.Infrastructure/Anthropic/AnthropicClient.cs
using Anthropic.SDK;
using Anthropic.SDK.Messaging;
using Polly;
using Polly.Retry;
using Streck.QC.Domain.Models;
using System.Text.Json;
using System.Text.Json.Serialization;

namespace Streck.QC.Infrastructure.Anthropic;

public interface IAnthropicClient
{
    Task<string> UploadPdfAsync(byte[] pdfBytes, string filename, CancellationToken ct = default);
    Task DeleteFileAsync(string fileId, CancellationToken ct = default);

    Task<ExtractionResult> ExtractCrossDocumentAsync(
        string poFileId, string cocFileId, string extractionPrompt,
        CancellationToken ct = default);
}

public record ExtractionResult(
    CrossDocumentExtraction Extraction,
    UsageMetadata Usage);

public record UsageMetadata(
    int InputTokens,
    int OutputTokens,
    int CacheReadTokens,
    int CacheWriteTokens,
    string Model);

public sealed class AnthropicClient : IAnthropicClient
{
    private readonly AnthropicSDKClient _client;
    private readonly string _model;
    private readonly string _systemPrompt;
    private readonly AsyncRetryPolicy _retryPolicy;
    private readonly ILogger<AnthropicClient> _logger;

    private static readonly string[] Betas =
    [
        "structured-outputs-2025-11-13",
        "files-api-2025-04-14",
    ];

    private static readonly JsonSerializerOptions JsonOpts = new()
    {
        PropertyNamingPolicy = JsonNamingPolicy.SnakeCaseLower,
        Converters = { new JsonStringEnumConverter(JsonNamingPolicy.SnakeCaseLower) },
    };

    public AnthropicClient(IConfiguration config, ILogger<AnthropicClient> logger)
    {
        var apiKey = config["Anthropic:ApiKey"]
            ?? throw new InvalidOperationException("Anthropic:ApiKey is not configured");

        _client = new AnthropicSDKClient(new APIAuthentication(apiKey));
        _model = config["Anthropic:Model"] ?? "claude-sonnet-4-5";
        _systemPrompt = File.ReadAllText("config/prompts/system.md");
        _logger = logger;

        _retryPolicy = Policy
            .Handle<AnthropicRateLimitException>()
            .Or<AnthropicServerException>()
            .Or<HttpRequestException>()
            .WaitAndRetryAsync(
                retryCount: 3,
                sleepDurationProvider: attempt => TimeSpan.FromSeconds(Math.Min(30, Math.Pow(2, attempt))),
                onRetry: (ex, ts, attempt, _) =>
                    _logger.LogWarning(ex, "Anthropic call failed (attempt {Attempt}), retrying in {Delay}",
                        attempt, ts));
    }

    // ──────────────── Files API ────────────────

    public async Task<string> UploadPdfAsync(byte[] pdfBytes, string filename, CancellationToken ct = default)
    {
        using var stream = new MemoryStream(pdfBytes);
        var result = await _client.Files.UploadAsync(stream, filename, "application/pdf",
            betas: Betas, cancellationToken: ct);

        _logger.LogInformation("File uploaded: {FileId} ({Filename}, {Size} bytes)",
            result.Id, filename, pdfBytes.Length);
        return result.Id;
    }

    public async Task DeleteFileAsync(string fileId, CancellationToken ct = default)
    {
        await _client.Files.DeleteAsync(fileId, betas: Betas, cancellationToken: ct);
    }

    // ──────────────── Extraction ────────────────

    public async Task<ExtractionResult> ExtractCrossDocumentAsync(
        string poFileId, string cocFileId, string extractionPrompt,
        CancellationToken ct = default)
    {
        return await _retryPolicy.ExecuteAsync(async () =>
        {
            var request = new MessageParameters
            {
                Model = _model,
                MaxTokens = 4096,
                Betas = Betas.ToList(),
                System =
                [
                    new SystemMessage
                    {
                        Text = _systemPrompt,
                        CacheControl = new CacheControl { Type = "ephemeral" }
                    }
                ],
                Messages =
                [
                    new Message
                    {
                        Role = RoleType.User,
                        Content =
                        [
                            new DocumentContent
                            {
                                Source = new FileSource { FileId = poFileId },
                                Title = "Production Order",
                                Citations = new CitationConfig { Enabled = true }
                            },
                            new DocumentContent
                            {
                                Source = new FileSource { FileId = cocFileId },
                                Title = "Certification of Compliance",
                                Citations = new CitationConfig { Enabled = true }
                            },
                            new TextContent { Text = extractionPrompt },
                        ]
                    }
                ],
                OutputFormat = new JsonSchemaFormat
                {
                    Schema = JsonSchemaGenerator.From<CrossDocumentExtraction>(JsonOpts),
                    Strict = true,
                }
            };

            var response = await _client.Messages.GetClaudeMessageAsync(request, ct);

            var extraction = JsonSerializer.Deserialize<CrossDocumentExtraction>(
                response.Content[0].Text ?? "",
                JsonOpts)
                ?? throw new InvalidOperationException("Could not deserialize Claude response");

            var usage = new UsageMetadata(
                InputTokens: response.Usage.InputTokens,
                OutputTokens: response.Usage.OutputTokens,
                CacheReadTokens: response.Usage.CacheReadInputTokens ?? 0,
                CacheWriteTokens: response.Usage.CacheCreationInputTokens ?? 0,
                Model: _model);

            _logger.LogInformation("Extraction complete: in={In} out={Out} cache_r={CR} cache_w={CW}",
                usage.InputTokens, usage.OutputTokens, usage.CacheReadTokens, usage.CacheWriteTokens);

            return new ExtractionResult(extraction, usage);
        });
    }
}
```

### What's different vs Python

- **`Polly`** is the .NET equivalent of `tenacity`. Same retry-with-backoff pattern.
- **`JsonSerializer`** is built into .NET. C# splits validation (records/attributes) and JSON parsing into separate libraries, where Python's Pydantic combines both.
- **`using var`** ≈ Python's `with` statement — ensures cleanup.
- **`?`** on types marks nullable. `string?` ≈ `Optional[str]`.
- **`async Task<T>`** explicitly returns the future. You can't accidentally fire-and-forget an async method (well, you can, but the compiler warns).

---

## 7. The Validation Engine

> **Python parallel:** Direct port of `app/services/validation.py`. Same YAML config (`config/validation_rules.yaml`), same pure-function design, same binary pass/fail.

```csharp
// Streck.QC.Application/Validation/ValidationEngine.cs
using System.Globalization;
using Streck.QC.Application.Normalization;
using Streck.QC.Domain.Enums;
using Streck.QC.Domain.Models;

namespace Streck.QC.Application.Validation;

public interface IValidationEngine
{
    ValidationReport Validate(CrossDocumentExtraction extraction, Guid jobId);
}

public sealed class ValidationEngine : IValidationEngine
{
    private readonly RuleLoader _rules;

    public ValidationEngine(RuleLoader rules) => _rules = rules;

    public ValidationReport Validate(CrossDocumentExtraction extraction, Guid jobId)
    {
        var po = ToFieldDictionary(extraction.ProductionOrder);
        var coc = ToFieldDictionary(extraction.Coc);
        var results = new List<FieldResult>();

        foreach (var rule in _rules.Rules)
        {
            po.TryGetValue(rule.Field, out var poField);
            coc.TryGetValue(rule.Field, out var cocField);
            results.Add(Compare(rule, poField, cocField));
        }

        var anyFailed = results.Any(r => r.Status == FieldStatus.FAIL);

        return new ValidationReport(
            JobId: jobId.ToString(),
            OverallStatus: anyFailed ? FieldStatus.FAIL : FieldStatus.PASS,
            FieldResults: results,
            FieldsChecked: results.Count,
            FieldsPassed: results.Count(r => r.Status == FieldStatus.PASS),
            FieldsFailed: results.Count(r => r.Status == FieldStatus.FAIL),
            ValidatedAt: DateTime.UtcNow);
    }

    private FieldResult Compare(RuleConfig rule, ExtractedField? po, ExtractedField? coc)
    {
        if (po is null || po.Value is null)
            return Missing(rule, "production_order", po, coc);
        if (coc is null || coc.Value is null)
            return Missing(rule, "coc", po, coc);

        try
        {
            var matches = rule.Comparison switch
            {
                "exact"    => po.Value.Trim() == coc.Value.Trim(),
                "semantic" => Normalizer.NormalizeString(po.Value) == Normalizer.NormalizeString(coc.Value),
                "date"     => Normalizer.NormalizeDate(po.Value) == Normalizer.NormalizeDate(coc.Value),
                "numeric"  => decimal.Parse(Normalizer.NormalizeNumeric(po.Value), CultureInfo.InvariantCulture)
                              == decimal.Parse(Normalizer.NormalizeNumeric(coc.Value), CultureInfo.InvariantCulture),
                "prefix"   => po.Value.StartsWith(coc.Value) || coc.Value.StartsWith(po.Value),
                _ => throw new InvalidOperationException($"Unknown comparison: {rule.Comparison}")
            };

            var status = matches ? FieldStatus.PASS : FieldStatus.FAIL;
            return new FieldResult(
                FieldName: rule.Field,
                Status: status,
                ComparisonType: ParseComparison(rule.Comparison),
                PoValue: po.Value, CocValue: coc.Value,
                PoRawValue: po.RawValueSeen, CocRawValue: coc.RawValueSeen,
                PoCitation: po.Citation, CocCitation: coc.Citation,
                Explanation: BuildExplanation(rule.Field, po, coc, matches));
        }
        catch (Exception ex) when (ex is FormatException or OverflowException or ArgumentException)
        {
            return new FieldResult(
                FieldName: rule.Field,
                Status: FieldStatus.FAIL,
                ComparisonType: ParseComparison(rule.Comparison),
                PoValue: po.Value, CocValue: coc.Value,
                PoRawValue: po.RawValueSeen, CocRawValue: coc.RawValueSeen,
                PoCitation: po.Citation, CocCitation: coc.Citation,
                Explanation: $"Normalization error: {ex.Message}");
        }
    }

    private FieldResult Missing(RuleConfig rule, string which, ExtractedField? po, ExtractedField? coc) => new(
        FieldName: rule.Field,
        Status: FieldStatus.FAIL,
        ComparisonType: ParseComparison(rule.Comparison),
        PoValue: po?.Value, CocValue: coc?.Value,
        PoRawValue: po?.RawValueSeen, CocRawValue: coc?.RawValueSeen,
        PoCitation: po?.Citation, CocCitation: coc?.Citation,
        Explanation: $"Field missing on {which}");

    private static ComparisonType ParseComparison(string s) =>
        Enum.Parse<ComparisonType>(s, ignoreCase: true);

    private static string BuildExplanation(string field, ExtractedField po, ExtractedField coc, bool matches)
    {
        if (matches) return $"{field} matches";
        var poRaw = po.RawValueSeen != po.Value;
        var cocRaw = coc.RawValueSeen != coc.Value;
        if (poRaw || cocRaw)
            return $"{field} differs after normalization: PO='{po.Value}' (raw '{po.RawValueSeen}') vs COC='{coc.Value}' (raw '{coc.RawValueSeen}')";
        return $"{field} differs: PO='{po.Value}' vs COC='{coc.Value}'";
    }

    private static Dictionary<string, ExtractedField?> ToFieldDictionary(object o)
    {
        // Reflect over record properties of type ExtractedField; map snake_case keys
        var dict = new Dictionary<string, ExtractedField?>();
        foreach (var prop in o.GetType().GetProperties())
        {
            if (prop.PropertyType == typeof(ExtractedField) ||
                prop.PropertyType == typeof(ExtractedField))
            {
                dict[ToSnake(prop.Name)] = prop.GetValue(o) as ExtractedField;
            }
        }
        return dict;
    }

    private static string ToSnake(string s) =>
        string.Concat(s.Select((c, i) => i > 0 && char.IsUpper(c) ? $"_{char.ToLower(c)}" : char.ToLower(c).ToString()));
}
```

### The Python equivalent for reference

```python
# What this C# code does, in Python terms:
class ValidationEngine:
    def __init__(self, rule_loader):
        self.rules = rule_loader

    def validate(self, extraction, job_id):
        po = extraction.production_order.model_dump()
        coc = extraction.coc.model_dump()
        results = []
        for rule in self.rules.rules:
            results.append(self._compare(rule, po.get(rule["field"]), coc.get(rule["field"])))
        # ... build ValidationReport
```

Same logic, different language.

---

## 8. The Normalizer (Static Utility Class)

```csharp
// Streck.QC.Application/Normalization/Normalizer.cs
using System.Globalization;
using System.Text.RegularExpressions;

namespace Streck.QC.Application.Normalization;

public static class Normalizer
{
    private static readonly string[] DateFormats =
    [
        "yyyy-MM-dd",
        "MM/dd/yyyy", "M/d/yyyy",
        "dd/MM/yyyy", "d/M/yyyy",
        "dd-MMM-yyyy", "d-MMM-yyyy",
        "dd-MMMM-yyyy", "d-MMMM-yyyy",
        "MMM d, yyyy", "MMMM d, yyyy",
        "yyyy/MM/dd",
        "dd.MM.yyyy",
    ];

    public static string NormalizeDate(string raw)
    {
        var s = raw.Trim();
        if (string.IsNullOrEmpty(s))
            throw new ArgumentException("Empty date string");

        foreach (var fmt in DateFormats)
        {
            if (DateTime.TryParseExact(s, fmt, CultureInfo.InvariantCulture, DateTimeStyles.None, out var dt))
                return dt.ToString("yyyy-MM-dd");
        }
        throw new FormatException($"Unrecognized date format: '{raw}'");
    }

    public static string NormalizeNumeric(string raw)
    {
        var s = raw.Trim();
        if (string.IsNullOrEmpty(s))
            throw new ArgumentException("Empty numeric");

        // EU format detection: '.' thousands, ',' decimal
        if (Regex.IsMatch(s, @"^-?\d{1,3}(\.\d{3})+,\d+$") ||
            Regex.IsMatch(s, @"^-?\d+,\d+$"))
            s = s.Replace(".", "").Replace(",", ".");
        else
            s = s.Replace(",", "");

        s = Regex.Replace(s, @"\s+", "");

        // Validate
        decimal.Parse(s, CultureInfo.InvariantCulture);
        return s;
    }

    public static string NormalizeString(string raw) =>
        string.Join(" ", raw.Trim()
                            .Split(' ', StringSplitOptions.RemoveEmptyEntries))
              .ToLowerInvariant();

    public static string NormalizeLotNumber(string raw) => raw.Trim();
}
```

> **Python parallel:** Static methods in C# ≈ module-level functions in Python. No instance needed; you call them on the class directly: `Normalizer.NormalizeDate("...")`.

---

## 9. The Extraction Service

```csharp
// Streck.QC.Application/Extraction/ExtractionService.cs
using System.Diagnostics;
using Streck.QC.Application.Audit;
using Streck.QC.Application.Notifications;
using Streck.QC.Application.Validation;
using Streck.QC.Infrastructure.Anthropic;
using Streck.QC.Infrastructure.BlobStorage;
using Streck.QC.Infrastructure.Persistence;

namespace Streck.QC.Application.Extraction;

public interface IExtractionService
{
    Task ProcessJobAsync(Guid jobId, CancellationToken ct = default);
}

public sealed class ExtractionService : IExtractionService
{
    private readonly IAnthropicClient _anthropic;
    private readonly IBlobStore _blob;
    private readonly IValidationEngine _validator;
    private readonly AppDbContext _db;
    private readonly IAuditService _audit;
    private readonly INotificationService _notifications;
    private readonly ILogger<ExtractionService> _logger;

    public ExtractionService(
        IAnthropicClient anthropic, IBlobStore blob, IValidationEngine validator,
        AppDbContext db, IAuditService audit, INotificationService notifications,
        ILogger<ExtractionService> logger)
    {
        _anthropic = anthropic; _blob = blob; _validator = validator;
        _db = db; _audit = audit; _notifications = notifications; _logger = logger;
    }

    public async Task ProcessJobAsync(Guid jobId, CancellationToken ct = default)
    {
        var job = await _db.Jobs.FindAsync([jobId], ct)
            ?? throw new InvalidOperationException($"Job {jobId} not found");

        job.Status = "EXTRACTING";
        await _db.SaveChangesAsync(ct);
        await _audit.RecordAsync(jobId, "system", "EXTRACTION_STARTED", null, ct);

        // 1. Fetch PDFs (parallel)
        var poBytesTask = _blob.DownloadAsync(job.PoBlobUrl, ct);
        var cocBytesTask = _blob.DownloadAsync(job.CocBlobUrl, ct);
        await Task.WhenAll(poBytesTask, cocBytesTask);

        // 2. Upload to Anthropic (parallel)
        var poFileTask = _anthropic.UploadPdfAsync(poBytesTask.Result, "production_order.pdf", ct);
        var cocFileTask = _anthropic.UploadPdfAsync(cocBytesTask.Result, "coc.pdf", ct);
        await Task.WhenAll(poFileTask, cocFileTask);

        // 3. Run extraction
        var sw = Stopwatch.StartNew();
        var extractionPrompt = await File.ReadAllTextAsync("config/prompts/extraction.md", ct);
        var (extraction, usage) = await _anthropic.ExtractCrossDocumentAsync(
            poFileTask.Result, cocFileTask.Result, extractionPrompt, ct);
        sw.Stop();

        // 4. Persist raw run
        _db.ExtractionRuns.Add(new ExtractionRunEntity
        {
            JobId = jobId,
            Model = usage.Model,
            InputTokens = usage.InputTokens,
            OutputTokens = usage.OutputTokens,
            CacheReadTokens = usage.CacheReadTokens,
            CacheWriteTokens = usage.CacheWriteTokens,
            LatencyMs = (int)sw.ElapsedMilliseconds,
            RawResponse = JsonSerializer.Serialize(extraction),
            ParsedResponse = JsonSerializer.Serialize(extraction),
        });

        // 5. Validate
        job.Status = "VALIDATING";
        await _db.SaveChangesAsync(ct);
        var report = _validator.Validate(extraction, jobId);

        // 6. Persist field results
        foreach (var fr in report.FieldResults)
        {
            _db.FieldResults.Add(new FieldResultEntity
            {
                JobId = jobId,
                FieldName = fr.FieldName,
                Status = fr.Status.ToString(),
                ComparisonType = fr.ComparisonType.ToString(),
                PoValue = fr.PoValue, CocValue = fr.CocValue,
                PoRawValue = fr.PoRawValue, CocRawValue = fr.CocRawValue,
                PoCitation = fr.PoCitation is null ? null : JsonSerializer.Serialize(fr.PoCitation),
                CocCitation = fr.CocCitation is null ? null : JsonSerializer.Serialize(fr.CocCitation),
                Explanation = fr.Explanation,
            });
        }

        // 7. Final status
        job.Status = report.FieldsFailed > 0 ? "FAILED" : "PASSED";
        job.CompletedAt = DateTime.UtcNow;
        await _db.SaveChangesAsync(ct);
        await _audit.RecordAsync(jobId, "system", "EXTRACTION_COMPLETED",
            new { status = job.Status, fields_failed = report.FieldsFailed }, ct);

        // 8. Notify on FAIL
        if (job.Status == "FAILED")
        {
            await _notifications.SendFailureAlertAsync(
                jobId.ToString(),
                extraction.ProductionOrder.LotNumber?.Value ?? "(unknown)",
                report.FieldResults
                    .Where(r => r.Status == FieldStatus.FAIL)
                    .Select(r => new FailedFieldInfo(r.FieldName, r.PoValue, r.CocValue))
                    .ToList(),
                ct);
        }

        // 9. Cleanup
        await Task.WhenAll(
            _anthropic.DeleteFileAsync(poFileTask.Result, ct),
            _anthropic.DeleteFileAsync(cocFileTask.Result, ct));

        _logger.LogInformation("Job {JobId} complete: {Status} ({FailedCount} failed, {Latency}ms)",
            jobId, job.Status, report.FieldsFailed, sw.ElapsedMilliseconds);
    }
}
```

> **`Task.WhenAll`** is `asyncio.gather` in Python. Same concurrent-await pattern.

---

## 10. The Background Worker (`Streck.QC.Workers/ExtractionWorker.cs`)

> **Python parallel:** `BackgroundService` ≈ a long-running async function in `workers/extraction_worker.py`. ASP.NET will keep it running for the host's lifetime.

```csharp
namespace Streck.QC.Workers;

public sealed class ExtractionWorker : BackgroundService
{
    private readonly IServiceScopeFactory _scopeFactory;
    private readonly IJobQueue _queue;
    private readonly ILogger<ExtractionWorker> _logger;

    public ExtractionWorker(IServiceScopeFactory scopeFactory, IJobQueue queue, ILogger<ExtractionWorker> logger)
    {
        _scopeFactory = scopeFactory; _queue = queue; _logger = logger;
    }

    protected override async Task ExecuteAsync(CancellationToken stoppingToken)
    {
        _logger.LogInformation("Worker started");

        while (!stoppingToken.IsCancellationRequested)
        {
            Guid? jobId = await _queue.DequeueAsync(TimeSpan.FromSeconds(30), stoppingToken);
            if (jobId is null) continue;

            using var scope = _scopeFactory.CreateScope();
            var svc = scope.ServiceProvider.GetRequiredService<IExtractionService>();
            try
            {
                await svc.ProcessJobAsync(jobId.Value, stoppingToken);
            }
            catch (Exception ex)
            {
                _logger.LogError(ex, "Job {JobId} failed", jobId.Value);
                await _queue.SendToDeadLetterAsync(jobId.Value, ex.Message, stoppingToken);
            }
        }
    }
}
```

The worker has its own `Program.cs` if deployed separately:

```csharp
// Streck.QC.Workers/Program.cs
var builder = Host.CreateApplicationBuilder(args);
// register services as in the API project
builder.Services.AddHostedService<ExtractionWorker>();
await builder.Build().RunAsync();
```

---

## 11. The Upload Controller

> **Python parallel:** `routers/uploads.py`. The `[ApiController]` attribute is like FastAPI's `APIRouter`; `[HttpPost]` is like `@router.post`; `IFormFile` is `UploadFile`.

```csharp
using Microsoft.AspNetCore.Authorization;
using Microsoft.AspNetCore.Mvc;
using Streck.QC.Application.Jobs;

namespace Streck.QC.Api.Controllers;

[ApiController]
[Route("api/verifications")]
[Authorize]
public class VerificationsController : ControllerBase
{
    private readonly IJobService _jobs;
    private readonly ILogger<VerificationsController> _logger;

    private const long MaxBytes = 32L * 1024L * 1024L;

    public VerificationsController(IJobService jobs, ILogger<VerificationsController> logger)
    {
        _jobs = jobs; _logger = logger;
    }

    [HttpPost]
    [ProducesResponseType(StatusCodes.Status202Accepted)]
    [ProducesResponseType(StatusCodes.Status415UnsupportedMediaType)]
    [ProducesResponseType(StatusCodes.Status413PayloadTooLarge)]
    public async Task<IActionResult> Create(IFormFile poFile, IFormFile cocFile)
    {
        if (poFile.ContentType != "application/pdf" || cocFile.ContentType != "application/pdf")
            return StatusCode(415, "Both files must be application/pdf");

        if (poFile.Length > MaxBytes || cocFile.Length > MaxBytes)
            return StatusCode(413, $"File exceeds {MaxBytes / 1024 / 1024} MB limit");

        var user = User.Identity?.Name ?? "anonymous";
        var jobId = await _jobs.CreateAndEnqueueAsync(
            poFile.OpenReadStream(),
            cocFile.OpenReadStream(),
            user);

        return Accepted(new
        {
            job_id = jobId,
            status_url = $"/api/verifications/{jobId}"
        });
    }

    [HttpGet("{jobId:guid}")]
    public async Task<IActionResult> Get(Guid jobId)
    {
        var result = await _jobs.GetWithDetailsAsync(jobId);
        return result is null ? NotFound() : Ok(result);
    }
}
```

---

## 12. The Override Controller (`FieldResultsController.cs`)

```csharp
[ApiController]
[Route("api/field_results")]
[Authorize]
public class FieldResultsController : ControllerBase
{
    private readonly AppDbContext _db;
    private readonly IAuditService _audit;
    private readonly INotificationService _notifications;

    public FieldResultsController(AppDbContext db, IAuditService audit, INotificationService notifications)
    {
        _db = db; _audit = audit; _notifications = notifications;
    }

    public record OverrideBody(string Action, string Notes);

    [HttpPatch("{id:guid}")]
    public async Task<IActionResult> Override(Guid id, [FromBody] OverrideBody body)
    {
        var fr = await _db.FieldResults.FindAsync(id);
        if (fr is null) return NotFound();

        var originalStatus = fr.Status;
        fr.ResolutionAction = body.Action;
        fr.ResolutionNotes = body.Notes;
        fr.ResolvedBy = User.Identity?.Name;
        fr.ResolvedAt = DateTime.UtcNow;
        await _db.SaveChangesAsync();

        var job = await _db.Jobs.FindAsync(fr.JobId);
        await _audit.RecordAsync(fr.JobId, User.Identity?.Name ?? "unknown",
            $"OVERRIDE_{body.Action}",
            new { field_name = fr.FieldName, notes = body.Notes });

        await _notifications.SendOverrideAlertAsync(
            fr.JobId.ToString(),
            job?.LotNumber ?? "(unknown)",
            fr.FieldName,
            User.Identity?.Name ?? "unknown",
            originalStatus,
            body.Notes);

        return Ok();
    }
}
```

---

## 13. Hot-Reload Rule Loader

> **Python parallel:** Uses `FileSystemWatcher` (`System.IO`) the way Python uses `watchdog`. Same idea: observe file, reload on change.

```csharp
// Streck.QC.Application/Validation/RuleLoader.cs
using YamlDotNet.Serialization;
using YamlDotNet.Serialization.NamingConventions;

namespace Streck.QC.Application.Validation;

public sealed class RuleLoader : IDisposable
{
    private readonly string _path;
    private readonly FileSystemWatcher _watcher;
    private readonly ILogger<RuleLoader> _logger;
    private readonly object _lock = new();
    private List<RuleConfig> _rules = new();
    private ConfidenceThresholds _thresholds = new();

    public RuleLoader(IConfiguration cfg, ILogger<RuleLoader> logger)
    {
        _path = cfg["Validation:RulesPath"] ?? "config/validation_rules.yaml";
        _logger = logger;

        Reload();

        var dir = Path.GetDirectoryName(Path.GetFullPath(_path))!;
        var name = Path.GetFileName(_path);
        _watcher = new FileSystemWatcher(dir, name)
        {
            NotifyFilter = NotifyFilters.LastWrite | NotifyFilters.FileName | NotifyFilters.Size,
            EnableRaisingEvents = true,
        };
        _watcher.Changed += (_, _) =>
        {
            try { Reload(); _logger.LogInformation("Rules reloaded from {Path}", _path); }
            catch (Exception ex) { _logger.LogError(ex, "Rule reload failed"); }
        };
    }

    public IReadOnlyList<RuleConfig> Rules
    {
        get { lock (_lock) { return _rules.ToList(); } }
    }

    public ConfidenceThresholds Thresholds
    {
        get { lock (_lock) { return _thresholds; } }
    }

    private void Reload()
    {
        var text = File.ReadAllText(_path);
        var data = new DeserializerBuilder()
            .WithNamingConvention(UnderscoredNamingConvention.Instance)
            .Build()
            .Deserialize<ValidationConfigYaml>(text);

        lock (_lock)
        {
            _rules = data.Rules;
            _thresholds = data.ConfidenceThresholds;
        }
    }

    public void Dispose() => _watcher.Dispose();
}

public class ValidationConfigYaml
{
    public List<RuleConfig> Rules { get; set; } = [];
    public ConfidenceThresholds ConfidenceThresholds { get; set; } = new();
}

public class RuleConfig
{
    public string Field { get; set; } = "";
    public string Comparison { get; set; } = "";
    public int ToleranceDays { get; set; }
    public string? Description { get; set; }
}

public class ConfidenceThresholds
{
    public double AutoPass { get; set; }
    public double RequireReviewBelow { get; set; }
}
```

---

## 14. Anthropic SDK Reference Notes

Useful nuggets when working with the C# Anthropic SDK:

- **Package:** `Anthropic.SDK` on NuGet
- **GitHub:** `anthropics/anthropic-sdk-dotnet` (official)
- **Main client:** `AnthropicSDKClient` constructed with `APIAuthentication(apiKey)`
- **Namespaces:**
  - `Anthropic.SDK` — client
  - `Anthropic.SDK.Messaging` — `MessageParameters`, content types, tools
  - `Anthropic.SDK.Files` — Files API
- **Files API:** `_client.Files.UploadAsync(stream, filename, contentType, betas:, ct:)` returns a `FileObject` with `Id`
- **Structured outputs:** Set `OutputFormat = new JsonSchemaFormat { Schema = ..., Strict = true }` on `MessageParameters`
- **Citations:** `CitationConfig { Enabled = true }` on `DocumentContent`
- **Prompt caching:** `CacheControl { Type = "ephemeral" }` on `SystemMessage` or content blocks
- **Beta headers:** Pass via `Betas` list on `MessageParameters`

---

## 15. Pro Tips for Python Developers Working in C#

- **Run with `dotnet watch run`** — equivalent to `uvicorn --reload`. Instant rebuild and restart on file save.
- **Run tests with `dotnet test`** — like `pytest`.
- **Use `dotnet ef migrations add Foo`** to generate an EF Core migration. Like `alembic revision --autogenerate -m "Foo"`.
- **`#nullable enable` in every file.** Forces nullable annotations. Treat warnings as errors (already set in `.csproj`).
- **`var` ≠ `auto` from C++.** It's local type inference; the variable is still strongly typed.
- **`init` properties** are settable only during construction. Use them on records.
- **`record` types** give you `==` by value, `with` expressions for non-destructive update, and `Deconstruct` for tuple-style unpacking. Use them for DTOs.
- **`record class` vs `record struct`:** Use `record` (= `record class`) by default. `record struct` is for tiny value types.
- **Don't `Task.Wait()` or `.Result`** — these block the thread and can deadlock. Always `await`.
- **Use `ConfigureAwait(false)` only in library code** — for app-level code, you don't need it.
- **`is null` not `== null`.** The `is` pattern handles overloaded `==`.

---

## 16. Testing — Python vs C#

| Concept | Python (pytest) | C# (xUnit) |
|---|---|---|
| Test function | `def test_foo():` | `[Fact] public void Foo()` |
| Parametrize | `@pytest.mark.parametrize` | `[Theory] [InlineData(...)]` |
| Async test | `async def test_foo()` + `pytest.mark.asyncio` | `[Fact] public async Task Foo()` |
| Assertion | `assert x == y` | `Assert.Equal(y, x)` (expected, actual) |
| Setup | fixture | constructor + `IDisposable` or class fixture |
| Mock | `unittest.mock` / `pytest-mock` | `Moq` |
| HTTP record | `vcrpy` | `WireMock.Net` |

```csharp
// xUnit equivalent of pytest parametrize
[Theory]
[InlineData("03/15/2027", "2027-03-15")]
[InlineData("15-Mar-2027", "2027-03-15")]
[InlineData("March 15, 2027", "2027-03-15")]
public void NormalizeDate_VariousFormats_ReturnsIso(string raw, string expected)
{
    Assert.Equal(expected, Normalizer.NormalizeDate(raw));
}
```

---

## 17. What Each C# Project Does — At-a-Glance Summary

| Project | What it does | Python parallel |
|---|---|---|
| `Streck.QC.Api` | HTTP entry, controllers, DI bootstrap | `app/main.py` + `routers/` |
| `Streck.QC.Application` | Services, business logic, orchestration | `app/services/` |
| `Streck.QC.Domain` | Pure models, enums, value objects | `app/models/` |
| `Streck.QC.Infrastructure` | Anthropic SDK, EF Core, Azure clients | `app/integrations/` |
| `Streck.QC.Workers` | Background services (`IHostedService`) | `app/workers/` |
| `Streck.QC.Cli` | Developer CLI commands | `app/cli/` |
| `Streck.QC.UnitTests` | Pure-function tests | `tests/unit/` |
| `Streck.QC.ReplayTests` | Validation engine against fixtures | `tests/replay/` |
| `Streck.QC.ContractTests` | Anthropic API with WireMock recordings | `tests/contract/` |
| `Streck.QC.IntegrationTests` | Live API (gated) | `tests/integration/` |

---

## 18. Things to NOT do in C#

- **Don't** put validation rules in code. They live in YAML.
- **Don't** modify the source PDFs. Highlighting writes a copy.
- **Don't** mix HTTP and business logic in controllers. Controllers call services; services don't know HTTP.
- **Don't** add severity. Binary only.
- **Don't** `Task.Wait()` or `.Result` in async paths — deadlock risk.
- **Don't** swallow exceptions silently. Log and rethrow or convert.
- **Don't** call the Claude API from anywhere except `AnthropicClient`. One chokepoint.
- **Don't** use `DbContext` from multiple threads simultaneously — it's not thread-safe. Use a scope per operation.
- **Don't** skip nullable annotations. The compiler is your friend.

---

Continue to `07_DEV_EXPERIENCE_AND_TESTING.md` for the developer toolchain that supports either implementation.
