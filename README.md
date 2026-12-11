# Project Canario

I dette prosjektet designet jeg en plattform for trygg utrulling av nettsider, og bygde en prototype av den på OpenStack. Plattformen bruker Docker Swarm, en felles GitLab CI/CD pipeline, staging og produksjon, automatisk rollback og feature flags.

## Hvorfor

Canario lager nettsider for artister, idrettsutøvere og andre kjente personer. De er flinke på design og utvikling, men har nesten ingen kontroll på hvordan sidene settes i drift. En utvikler retter rett på den levende serveren mens publikum besøker den samme serveren. Det finnes ingen versjonskontroll og ingen automatiske tester.

Det gikk galt da Canario publiserte turnédatoene til Eminem. En skrivefeil i stilarket gjorde skriften så stor at siden var uleselig i flere timer. Hendelsen viste fire svakheter:

* Endringen ble lagt ut uten å bli testet.
* Siden var fortsatt oppe, så en enkel oppetidssjekk ville ikke ha merket noe.
* Det fantes ingen tidligere versjon å gå tilbake til.
* Rettingen ble forsinket fordi teamet først måtte finne utvikleren som hadde ansvaret, og han hadde gått hjem for dagen.

Målet mitt var en plattform der ingen utestet endring når publikum, der hver utgivelse kan spores, og der en tidligere versjon kan hentes tilbake på kort tid.

![Problemer og løsninger](docs/bilder/01_problemer_og_losninger.png)

*De sju problemene fra caset, og løsningen jeg foreslår for hvert av dem.*

## Oppsett

* Fire virtuelle maskiner med Ubuntu 26.04 i OpenStack
* Docker Swarm med én manager og to workers, Docker Engine 29
* GitLab med en egen runner, et container registry og GitLab feature flags
* To kundesider skrevet i Python med FastAPI: site1 (Eminem) og site2 (Lucki)
* Stylelint for å sjekke CSS, og Unleash klienten for feature flags

```
canario-project/
├── ci-templates/
│   └── canario-web-pipeline.yml   # den felles pipelinen
├── site1/                         # Eminem
│   ├── .gitlab-ci.yml             # bare sidens egne verdier
│   ├── Dockerfile
│   ├── stack.yml                  # én stack fil for staging og produksjon
│   └── app/                       # FastAPI, mal og CSS
├── site2/                         # Lucki, samme oppbygning
└── docs/bilder/
```

I GitLab lå dette som tre separate repoer i gruppen `canario-project`. Her har jeg samlet dem i ett repo, så det er lettere å se hvordan delene henger sammen.

## Arkitektur

![Arkitektur](docs/bilder/02_arkitektur.png)

*Den fulle plattformen. De gule delene er med i prototypen, de grå er bare med i designet.*

Utvikleren dytter koden til GitLab og retter aldri på serveren. En felles pipeline tester koden og bygger et container image, som deretter kjøres i et Docker Swarm cluster. Hver nettside har en egen stack for staging og en for produksjon. I det fulle designet står det en lastbalanserer foran clusteret, for eksempel to HAProxy noder som deler en flytende IP adresse, og et CDN for sidene med mye trafikk. Publikum ser bare versjoner som har bestått testene.

## 1. Swarm clusteret på OpenStack

![Prototypen på OpenStack](docs/bilder/04_prototype_openstack.png)

Clusteret består av tre virtuelle maskiner: `canario-manager`, `canario-worker1` og `canario-worker2`. En fjerde maskin, `moriavm`, kjører GitLab runneren. Den bygger og tester imagene, og deployer dem ved å koble seg til manageren over SSH. Bygging og kjøring skjer altså på forskjellige maskiner.

![Virtuelle maskiner](docs/bilder/08_vm_openstack.png)

Manageren står i modusen `Drain`, så den bare styrer clusteret og ikke kjører noen nettsider selv. Alle containerne havner på de to workerne.

![Swarm noder](docs/bilder/09_swarm_noder.png)

## 2. Én stack fil for alle miljøer

![Stack filen](docs/bilder/10_stack_fil.png)

Begge miljøene, staging og produksjon, bruker den samme `stack.yml`. Pipelinen fyller inn verdiene, for eksempel porten og antall replikaer. Tre ting i filen var viktige for meg:

* **Health check:** hver container spør `/health` hvert tiende sekund. Svarer den ikke tre ganger på rad, regnes den som syk.
* **Plassering:** containerne kjører bare på workerne, og aldri mer enn én replika på hver worker.
* **Oppdatering:** Swarm følger med på den nye containeren i 30 sekunder. Blir den syk i den tiden, går Swarm tilbake til forrige versjon av seg selv.

Produksjon kjører to replikaer og staging én. Produksjon bruker port 8001 og 8002, mens staging bruker 9001 og 9002. Begge sidene i produksjon kjører det samme imaget som ble testet i staging.

![Tjenester og porter](docs/bilder/11_tjenester_og_porter.png)

Fordi det maks kan være én replika per worker, kjører de to replikaene i produksjon alltid på hver sin maskin. Faller én worker ut, er siden fortsatt oppe.

![Replikaer for site1](docs/bilder/12_site1_replikaer.png)
![Replikaer for site2](docs/bilder/13_site2_replikaer.png)

## 3. Felles pipeline med versjoner

Alle repoene lå i den samme GitLab gruppen.

![GitLab gruppen](docs/bilder/14_gitlab_gruppe.png)

Selve pipelinen ligger i [`ci-templates/canario-web-pipeline.yml`](ci-templates/canario-web-pipeline.yml). Hver nettside har en kort `.gitlab-ci.yml` som henter malen og bare setter seks egne verdier: navnet på siden, portene og teksten som skal stå på forsiden.

![site1 sin .gitlab-ci.yml](docs/bilder/18_site1_gitlab_ci.png)

Det betyr at en retting eller en ny sjekk bare trenger å legges inn ett sted. En ny nettside kan ta i bruk den samme pipelinen ved å fylle inn noen få verdier.

Pipelinen har fem steg:

![Pipeline for site1](docs/bilder/05_pipeline_site1.png)

1. **lint:** Stylelint sjekker CSS filene. Reglene ligger i malen, så alle sidene blir sjekket likt. Repoet monteres skrivebeskyttet, så jobben ikke kan endre noe.
2. **build:** bygger et image og gir det pipelinenummeret som tag, for eksempel `v20`. Da kan hver utgivelse spores tilbake til pipelinen som laget den.
3. **test:** starter en midlertidig container, henter forsiden og sjekker at den riktige teksten står der. Containeren slettes etterpå, også når testen feiler.
4. **staging:** deployes automatisk, men bare fra `main`.
5. **production:** krever at noen trykker på en knapp, og bruker det samme imaget som ble testet i staging.

En merge request kjører bare de tre første stegene. Først når endringen er godkjent og flettet inn i `main`, kan den gå videre til staging og produksjon. Etter hver deploy sjekker pipelinen siden på nytt utenfra, gjennom clusteret.

![Pipeline malen, del 1](docs/bilder/15_pipeline_mal_del1.png)
![Pipeline malen, del 2](docs/bilder/16_pipeline_mal_del2.png)
![Pipeline malen, del 3](docs/bilder/17_pipeline_mal_del3.png)

Malen har versjoner, så en endring ikke treffer alle sidene på en gang. Da jeg endret produksjonsoppsettet så replikaene skulle havne på forskjellige workers, ga jeg det ut som malversjon `v1.1`. Deretter flyttet jeg de to sidene fra `v1.0` til `v1.1` i hver sin commit, så jeg kunne teste én side før jeg tok den neste.

## 4. Automatisk rollback

For å teste rollback ga jeg staging for site1 en health check som alltid feiler. Swarm merket at den nye containeren var syk, stoppet oppdateringen og gikk tilbake til forrige versjon av seg selv. Siden svarte hele tiden, fordi den gamle containeren fortsatt kjørte.

![Rollback](docs/bilder/19_rollback.png)

Produksjon bruker `stop-first`. Én replika stoppes og byttes ut mens den andre fortsetter å ta imot besøkende. Staging har bare én replika, så der brukes `start-first`, der den nye containeren starter før den gamle stoppes. Tidligere versjoner kan også hentes tilbake for hånd i GitLab Environments, ved å kjøre produksjonsjobben på nytt fra en eldre pipeline med dens opprinnelige tag.

Én ting er viktig å være ærlig om: health checken sjekker bare at siden svarer. Den ville altså ikke ha oppdaget Eminem hendelsen, der siden lastet helt fint, men innholdet var uleselig.

## 5. Feature flags

![Hvordan feature flags fungerer](docs/bilder/06_feature_flags.png)

Med feature flags kan innhold skrus av og på uten å bygge et nytt image eller deploye på nytt. På site1 styrer tre flagg hver sin del av siden: `tour_dates`, `tickets` og `merch`. Hvert flagg kan stilles ulikt i staging og produksjon.

![Feature flags i GitLab](docs/bilder/21_feature_flags_gitlab.png)

Appen bruker en Unleash klient som henter flaggene fra GitLab hvert tiende sekund. En endring blir synlig etter at siden lastes inn på nytt. Nye turnédatoer kan dermed testes i staging og skrus på i produksjon den dagen turneen faktisk blir annonsert.

![Koden for feature flags](docs/bilder/20_feature_flag_kode.png)

Det viktigste var hva som skjer når noe feiler. Er GitLab nede når containeren starter, er alle flaggene av. Da vises ikke innhold som ennå ikke skal være offentlig. Feiler flaggtjenesten, skal den heller aldri kunne ta ned selve nettsiden.

| Flaggene av | Flaggene på |
|---|---|
| ![site1 med flaggene av](docs/bilder/23_site1_flagg_av.jpg) | ![site1 med flaggene på](docs/bilder/22_site1_flagg_pa.png) |

## 6. Sikkerhet

Siden alle nettsidene kjører på samme plattform, kan en svakhet i én del ramme flere kunder. Dette gjorde jeg i prototypen:

* Containerne kjører som en vanlig bruker, ikke som root.
* Clusteret henter images med et deploy token som bare kan lese fra registryet.
* Produksjon kan bare deployes fra `main`, og bare med en manuell godkjenning.
* Testcontaineren lytter bare på `127.0.0.1` på runneren.

I det fulle designet skal nøkkelen til feature flags ligge i Docker secrets, pipelinen skal deploye med en konto som bare har tilgangen den trenger, og lastbalansereren skal sørge for HTTPS.

## Overvåking i det fulle designet

![Overvåking](docs/bilder/03_overvaking.png)

Prometheus samler målinger fra alle noder og containere, og sjekker hver nettside fra den besøkendes side: svarer siden, og viser den riktig innhold? Grafana viser dette i dashboards og varsler utvikleren som har vakt. Overvåkingen kjører utenfor clusteret, så den kan melde fra selv om hele clusteret går ned. I motsetning til en vanlig oppetidssjekk ville dette ha fanget Eminem hendelsen.

## Overgangen til ny plattform

Canario kan ikke flytte over hundre nettsider samtidig mens utviklingen fortsetter. Derfor delte jeg overgangen inn i fem faser, der hver fase har krav som må være oppfylt før man går videre. De gamle serverne står til hver side er flyttet.

![Overgangsplan](docs/bilder/07_overgangsplan.png)

Prototypen dekker fase 1, pluss Swarm, staging, produksjon, rollback og feature flags fra fase 2 og 3.

## Hva prototypen ikke har

Jeg vil være tydelig på hva som mangler, sammenlignet med designet:

* Bare én manager i stedet for tre. Faller den ut, fortsetter sidene å kjøre, men clusteret kan ikke oppdateres før manageren er tilbake.
* De virtuelle maskinene er satt opp for hånd, ikke fra kode.
* Ingen lastbalanserer, HTTPS eller domenenavn. Sidene nås bare inne i OpenStack nettverket, med IP adresse og port.
* Ingen CDN, overvåking, vaktordning, sammenligning av skjermbilder eller blue/green deployment.
* Nøkkelen til feature flags ligger som en vanlig variabel, og runneren deployer med en konto som har mer tilgang enn den trenger.

## Alternativer jeg vurderte

Kubernetes har flere funksjoner enn Docker Swarm, men er også mer krevende å drifte. Canario har lite erfaring med drift, så jeg valgte det enkleste som løser problemet. Siden alt allerede kjører i containere, kan de bytte til Kubernetes senere hvis de vokser. Statisk hosting gjennom et CDN hadde vært billigere, men da kunne ikke flaggklienten kjøre inne i appen.

## Hva jeg lærte

* En test er bare så god som det den faktisk sjekker. Stylelint godtar en verdi som er gyldig, men feil, for eksempel `26rem` i stedet for `2.6rem`. Det var nettopp en slik feil som tok ned Eminem siden.
* Det å tenke gjennom hva som skjer når noe feiler, var vel så viktig som å få ting til å virke. Det gjelder både rollback og hva flaggene gjør når GitLab er nede.
* Versjoner på pipelinen gjorde det trygt å endre den. Jeg kunne teste en ny versjon på én side før resten fulgte etter.
* En felles plattform har en ulempe: faller en felles del som GitLab ut, stopper utgivelsene for alle kundene samtidig.

## Kjøre det selv

Pipelinen forutsetter en GitLab instans med en runner som har taggen `canario`, et Docker Swarm cluster og disse variablene:

* På gruppen: `REGISTRY_DEPLOY_USER` og `REGISTRY_DEPLOY_TOKEN`, et deploy token med `read_registry`
* På hvert prosjekt: `UNLEASH_INSTANCE_ID`, fra Deploy > Feature flags > Configure
* I malen: `MANAGER_IP` og `SWARM_MANAGER` må peke på din egen manager

Siden kan også kjøres lokalt uten flagg:

```bash
cd site1
docker build -t site1 .
docker run --rm -p 8000:8000 site1
# åpne http://localhost:8000, og alle flaggene er av
```

---

Bildet av Eminem er brukt under lisensen [CC BY 2.0](https://creativecommons.org/licenses/by/2.0/). Se [CREDITS.md](CREDITS.md) for kilde og fotograf.
