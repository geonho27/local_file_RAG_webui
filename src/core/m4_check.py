import torch

def check_m4_acceleration():
    print("-" * 30)
    # MPS(Metal Performance Shaders) 지원 여부 확인
    if torch.backends.mps.is_available():
        mps_device = torch.device("mps")
        print("✅ Apple Silicon GPU (MPS) 가 활성화되었습니다!")
        
        # 간단한 행렬 연산 테스트
        x = torch.ones(5, 5, device=mps_device)
        print(f"🚀 M4 GPU 연산 결과: \n{x}")
    else:
        print("⚠️ MPS 장치를 찾을 수 없습니다. CPU로 동작합니다.")
    print("-" * 30)

if __name__ == "__main__":
    check_m4_acceleration()