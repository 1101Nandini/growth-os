import uuid
from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession
from app.core.database import get_db
from app.core.tenancy import TenantContext, require_path_tenant
from app.models.brand import BrandKit, BrandProfile, BrandRuleProposal
from app.repositories.base import TenantRepository
from app.schemas.brand import (
    BrandKitRead,
    BrandKitUpdate,
    BrandProfileRead,
    BrandProfileUpdate,
    BrandRuleProposalRead,
    KnowledgeCreate,
)
from app.services.memory import chunk_text, store_knowledge_chunks

router = APIRouter(prefix="/clients/{client_id}", tags=["brand"])


@router.get("/brand-kit", response_model=BrandKitRead)
async def get_brand_kit(
    tenant: TenantContext = Depends(require_path_tenant),
    db: AsyncSession = Depends(get_db),
):
    kit = (await db.execute(select(BrandKit).where(BrandKit.client_id == tenant.client_id))).scalar_one_or_none()
    if kit is None:
        raise HTTPException(status_code=404, detail="Brand kit not found")
    return kit


@router.put("/brand-kit", response_model=BrandKitRead)
async def update_brand_kit(
    payload: BrandKitUpdate,
    tenant: TenantContext = Depends(require_path_tenant),
    db: AsyncSession = Depends(get_db),
):
    kit = (await db.execute(select(BrandKit).where(BrandKit.client_id == tenant.client_id))).scalar_one_or_none()
    if kit is None:
        kit = BrandKit(client_id=tenant.client_id)
        db.add(kit)
    for k, v in payload.model_dump(exclude_none=True).items():
        setattr(kit, k, v)
    await db.commit()
    await db.refresh(kit)
    return kit


@router.get("/brand-profile", response_model=list[BrandProfileRead])
async def get_brand_profile_versions(
    tenant: TenantContext = Depends(require_path_tenant),
    db: AsyncSession = Depends(get_db),
):
    rows = list(
        (
            await db.execute(
                select(BrandProfile)
                .where(BrandProfile.client_id == tenant.client_id)
                .order_by(BrandProfile.version.desc())
            )
        ).scalars().all()
    )
    return rows


@router.put("/brand-profile", response_model=BrandProfileRead)
async def update_brand_profile_versioned(
    payload: BrandProfileUpdate,
    tenant: TenantContext = Depends(require_path_tenant),
    db: AsyncSession = Depends(get_db),
):
    """Create a new versioned BrandProfile instead of silently overwriting prior versions."""
    active = (
        await db.execute(
            select(BrandProfile)
            .where(BrandProfile.client_id == tenant.client_id, BrandProfile.is_active.is_(True))
            .order_by(BrandProfile.version.desc())
            .limit(1)
        )
    ).scalar_one_or_none()

    prev_ver = active.version if active else 0
    await db.execute(update(BrandProfile).where(BrandProfile.client_id == tenant.client_id).values(is_active=False))
    new_profile = BrandProfile(
        client_id=tenant.client_id,
        version=prev_ver + 1,
        tone=payload.tone if payload.tone is not None else (active.tone if active else "professional"),
        voice_rules=payload.voice_rules if payload.voice_rules is not None else (list(active.voice_rules) if active else []),
        banned_words=payload.banned_words if payload.banned_words is not None else (list(active.banned_words) if active else []),
        banned_claims=payload.banned_claims if payload.banned_claims is not None else (list(active.banned_claims) if active else []),
        icp=dict(active.icp) if active else {},
        offer=payload.offer if payload.offer is not None else (active.offer if active else None),
        positioning=payload.positioning if payload.positioning is not None else (active.positioning if active else None),
        proof_points=payload.proof_points if payload.proof_points is not None else (list(active.proof_points) if active else []),
        content_pillars=payload.content_pillars if payload.content_pillars is not None else (list(active.content_pillars) if active else []),
        is_active=True,
        change_reason=payload.change_reason or "Operator updated Brand Brain",
    )
    db.add(new_profile)
    await db.commit()
    await db.refresh(new_profile)
    return new_profile


@router.get("/brand-proposals", response_model=list[BrandRuleProposalRead])
async def list_brand_proposals(
    tenant: TenantContext = Depends(require_path_tenant),
    db: AsyncSession = Depends(get_db),
):
    repo = TenantRepository(db, tenant.client_id)
    return await repo.list_scoped(BrandRuleProposal, order_by=BrandRuleProposal.created_at.desc())


@router.post("/brand-proposals/{proposal_id}/confirm", response_model=BrandProfileRead)
async def confirm_brand_proposal(
    proposal_id: uuid.UUID,
    tenant: TenantContext = Depends(require_path_tenant),
    db: AsyncSession = Depends(get_db),
):
    repo = TenantRepository(db, tenant.client_id)
    prop = await repo.assert_owned(BrandRuleProposal, proposal_id, detail="Brand rule proposal not found")
    if prop.status != "pending":
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=f"Proposal already {prop.status}")

    active = (
        await db.execute(
            select(BrandProfile)
            .where(BrandProfile.client_id == tenant.client_id, BrandProfile.is_active.is_(True))
            .order_by(BrandProfile.version.desc())
            .limit(1)
        )
    ).scalar_one_or_none()
    if active is None:
        raise HTTPException(status_code=404, detail="Active brand profile not found")

    voice_rules = list(active.voice_rules)
    banned_words = list(active.banned_words)
    banned_claims = list(active.banned_claims)
    if prop.category == "banned_word":
        if prop.rule_text not in banned_words:
            banned_words.append(prop.rule_text)
    elif prop.category == "banned_claim":
        if prop.rule_text not in banned_claims:
            banned_claims.append(prop.rule_text)
    else:
        if prop.rule_text not in voice_rules:
            voice_rules.append(prop.rule_text)

    await db.execute(update(BrandProfile).where(BrandProfile.client_id == tenant.client_id).values(is_active=False))
    new_ver = active.version + 1
    new_profile = BrandProfile(
        client_id=tenant.client_id,
        version=new_ver,
        voice_rules=voice_rules,
        tone=active.tone,
        banned_words=banned_words,
        banned_claims=banned_claims,
        icp=active.icp,
        offer=active.offer,
        positioning=active.positioning,
        proof_points=active.proof_points,
        content_pillars=active.content_pillars,
        is_active=True,
        change_reason=f"Operator confirmed brand rule proposal: {prop.rule_text}",
    )
    db.add(new_profile)
    prop.status = "approved"
    prop.reviewed_by = "operator"
    prop.applied_profile_version = new_ver
    await db.commit()
    await db.refresh(new_profile)
    return new_profile


@router.post("/brand-proposals/{proposal_id}/reject", response_model=BrandRuleProposalRead)
async def reject_brand_proposal(
    proposal_id: uuid.UUID,
    tenant: TenantContext = Depends(require_path_tenant),
    db: AsyncSession = Depends(get_db),
):
    repo = TenantRepository(db, tenant.client_id)
    prop = await repo.assert_owned(BrandRuleProposal, proposal_id, detail="Brand rule proposal not found")
    prop.status = "rejected"
    prop.reviewed_by = "operator"
    await db.commit()
    await db.refresh(prop)
    return prop


@router.post("/knowledge", status_code=status.HTTP_201_CREATED)
async def add_knowledge(
    payload: KnowledgeCreate,
    tenant: TenantContext = Depends(require_path_tenant),
    db: AsyncSession = Depends(get_db),
):
    chunks = chunk_text(payload.content)
    stored = await store_knowledge_chunks(
        db=db,
        client_id=tenant.client_id,
        kind=payload.kind,
        source=payload.source,
        texts=chunks,
    )
    await db.commit()
    return {"chunks_stored": len(stored)}
